from __future__ import annotations

import json
import re
from collections import defaultdict
from hashlib import sha1
from typing import Any

from falkordb import FalkorDB

from backend.helper.cypher_helper import validate_cypher
from backend.models import EdgeOut, GraphEdge, GraphNode, NodeOut
from backend.services.tabular_schema import TableSchema


def _stable_id(*parts: str) -> str:
    digest = sha1("|".join(parts).encode("utf-8")).hexdigest()
    return digest[:16]


class InMemoryGraph:
    """Helper container to hold in-memory graph nodes, edges, and file indices."""
    def __init__(self) -> None:
        self.nodes: dict[str, GraphNode] = {}
        self.edges: dict[str, GraphEdge] = {}
        self.file_index: dict[str, set[str]] = defaultdict(set)


class GraphStore:
    """Graph store abstraction that connects to FalkorDB when available and falls back to memory."""

    def __init__(self, redis_url: str, use_falkordb: bool = True) -> None:
        self.redis_url = redis_url
        self.use_falkordb = use_falkordb and FalkorDB is not None
        self._falkordb: FalkorDB | None = None
        self._graphs: dict[str, InMemoryGraph] = defaultdict(InMemoryGraph)
        self._ensure_connection()

    def _ensure_connection(self) -> None:
        if not self.use_falkordb or FalkorDB is None:
            self.use_falkordb = False
            return
        try:
            # We connect to FalkorDB using the redis url
            self._falkordb = FalkorDB.from_url(self.redis_url)
            # Test connection
            self._falkordb.list_graphs()
        except Exception:
            self._falkordb = None
            self.use_falkordb = False

    @property
    def backend_name(self) -> str:
        return "falkordb" if self.use_falkordb and self._falkordb is not None else "memory"

    def ping(self) -> bool:
        if not self.use_falkordb or self._falkordb is None:
            return False
        try:
            self._falkordb.list_graphs()
            return True
        except Exception:
            return False

    def list_graphs(self) -> list[str]:
        """List all available graph names."""
        if self.use_falkordb and self._falkordb is not None:
            try:
                return self._falkordb.list_graphs()
            except Exception:
                return list(self._graphs.keys()) or ["graph_rag"]
        else:
            keys = list(self._graphs.keys())
            if "graph_rag" not in keys:
                keys.append("graph_rag")
            return sorted(keys)

    def clear(self, graph_name: str = "graph_rag") -> None:
        """Clear the specified graph."""
        if self.use_falkordb and self._falkordb is not None:
            try:
                g = self._falkordb.select_graph(graph_name)
                g.delete()
            except Exception:
                pass
        else:
            if graph_name in self._graphs:
                del self._graphs[graph_name]

    def merge_node(self, graph_name: str, label: str, properties: dict[str, Any], node_id: str | None = None) -> GraphNode:
        """Merge a node into the specified graph."""
        node_id = node_id or _stable_id(label, json.dumps(properties, sort_keys=True, default=str))
        
        if self.use_falkordb and self._falkordb is not None:
            g = self._falkordb.select_graph(graph_name)
            safe_label = re.sub(r'[^A-Za-z0-9_]', '', label)
            if not safe_label:
                safe_label = "Node"
            
            props = dict(properties)
            props["id"] = node_id
            props["name"] = props.get("name") or props.get("title") or node_id

            query = f"MERGE (n:{safe_label} {{id: $id}}) SET n += $props RETURN n"
            params = {"id": node_id, "props": props}
            g.query(query, params)
            return GraphNode(id=node_id, label=label, properties=props)
        else:
            g = self._graphs[graph_name]
            existing = g.nodes.get(node_id)
            if existing is not None:
                existing.properties.update(properties)
                existing.label = label or existing.label
                return existing
            node = GraphNode(id=node_id, label=label, properties=dict(properties))
            g.nodes[node_id] = node
            return node

    def merge_edge(
        self,
        graph_name: str,
        source: str,
        target: str,
        edge_type: str,
        properties: dict[str, Any] | None = None,
        edge_id: str | None = None,
    ) -> GraphEdge:
        """Merge an edge into the specified graph."""
        properties = properties or {}
        edge_id = edge_id or _stable_id(source, target, edge_type, json.dumps(properties, sort_keys=True, default=str))
        
        if self.use_falkordb and self._falkordb is not None:
            g = self._falkordb.select_graph(graph_name)
            safe_type = re.sub(r'[^A-Za-z0-9_]', '', edge_type)
            if not safe_type:
                safe_type = "RELATED_TO"
            
            props = dict(properties)
            props["id"] = edge_id

            query = (
                f"MATCH (a {{id: $source}}), (b {{id: $target}}) "
                f"MERGE (a)-[r:{safe_type}]->(b) "
                f"SET r += $props "
                f"RETURN r"
            )
            params = {"source": source, "target": target, "props": props}
            g.query(query, params)
            return GraphEdge(id=edge_id, source=source, target=target, type=edge_type, properties=props)
        else:
            g = self._graphs[graph_name]
            existing = g.edges.get(edge_id)
            if existing is not None:
                existing.properties.update(properties)
                return existing
            edge = GraphEdge(id=edge_id, source=source, target=target, type=edge_type, properties=dict(properties))
            g.edges[edge_id] = edge
            return edge

    def register_file(self, graph_name: str, filename: str, node_ids: list[str]) -> None:
        """Register files to nodes correlation (only used in memory fallback)."""
        if not self.use_falkordb:
            g = self._graphs[graph_name]
            g.file_index[filename].update(node_ids)

    def schema_for_llm(self, graph_name: str = "graph_rag") -> dict[str, Any]:
        if not self.use_falkordb or self._falkordb is None:
            return self.schema(graph_name)
        g = self._falkordb.select_graph(graph_name)

        node_schema = {}
        rel_schema = []

        # Labels
        labels = [r[0] for r in g.query("CALL db.labels()").result_set]

        for label in labels:
            q = f"""
            MATCH (n:{label})
            WITH n LIMIT 20
            UNWIND keys(n) AS k
            RETURN DISTINCT k
            """
            props = sorted([r[0] for r in g.query(q).result_set])
            node_schema[label] = props

        # Relationship structure
        q = """
        MATCH (a)-[r]->(b)
        WITH labels(a)[0] AS from_label,
             type(r) AS rel_type,
             labels(b)[0] AS to_label,
             keys(r) AS rel_props
        RETURN DISTINCT from_label, rel_type, to_label, rel_props
        """

        for row in g.query(q).result_set:
            rel_schema.append({
                "from": row[0],
                "type": row[1],
                "to": row[2],
                "properties": row[3],
            })

        return {
            "nodes": node_schema,
            "relationships": rel_schema,
        }

    def schema(self, graph_name: str = "graph_rag") -> dict[str, Any]:
        """Fetch the schema metadata for the specified graph."""
        if self.use_falkordb and self._falkordb is not None:
            g = self._falkordb.select_graph(graph_name)
            try:
                # Node count
                node_count = g.query("MATCH (n) RETURN count(n)").result_set[0][0]
                # Edge count
                edge_count = g.query("MATCH ()-[r]->() RETURN count(r)").result_set[0][0]
                # Labels
                labels_res = g.query("CALL db.labels()").result_set
                labels = sorted([row[0] for row in labels_res])
                # Relationship types
                rel_types_res = g.query("CALL db.relationshipTypes()").result_set
                rel_types = sorted([row[0] for row in rel_types_res])
                # Property keys
                prop_keys_res = g.query("CALL db.propertyKeys()").result_set
                prop_keys = sorted([row[0] for row in prop_keys_res])
            except Exception:
                labels, rel_types, prop_keys = [], [], []
                node_count, edge_count = 0, 0
            return {
                "labels": labels,
                "relationship_types": rel_types,
                "property_keys": prop_keys,
                "node_count": node_count,
                "edge_count": edge_count,
            }
        else:
            g = self._graphs[graph_name]
            labels = sorted({node.label for node in g.nodes.values()})
            rel_types = sorted({edge.type for edge in g.edges.values()})
            property_keys = sorted({key for node in g.nodes.values() for key in node.properties.keys()})
            return {
                "labels": labels,
                "relationship_types": rel_types,
                "property_keys": property_keys,
                "node_count": len(g.nodes),
                "edge_count": len(g.edges),
            }

    def _normalize_terms(self, text: str) -> list[str]:
        terms = [t for t in re.findall(r"[A-Za-z0-9_\-]+", text.lower()) if len(t) > 2]
        return list(dict.fromkeys(terms))

    def _build_cypher(self, question: str, terms: list[str]) -> str:
        if not terms:
            return "MATCH (n) RETURN n LIMIT 10"
        escaped = [term.replace("'", "\\'") for term in terms[:5]]
        patterns = " OR ".join(
            f"(toLower(coalesce(n.name, '')) CONTAINS '{term}' OR "
            f"toLower(coalesce(n.title, '')) CONTAINS '{term}' OR "
            f"toLower(coalesce(n.content, '')) CONTAINS '{term}')"
            for term in escaped
        )
        return f"MATCH (n) WHERE {patterns} RETURN n LIMIT 10 // question: {question[:120]}"

    def search(self, question: str, limit: int = 8, graph_name: str = "graph_rag") -> dict[str, Any]:
        """Search the specified graph for nodes matching the query terms."""
        terms = self._normalize_terms(question)
        nodes: list[GraphNode] = []
        edges: list[GraphEdge] = []
        cypher = self._build_cypher(question, terms)

        if self.use_falkordb and self._falkordb is not None:
            g = self._falkordb.select_graph(graph_name)
            try:
                res = g.query(cypher)
                node_ids = set()
                for row in res.result_set:
                    for col in row:
                        if hasattr(col, "labels") and hasattr(col, "properties"):
                            node_id = col.properties.get("id") or str(col.id)
                            label = col.labels[0] if col.labels else "Node"
                            if node_id not in node_ids:
                                node_ids.add(node_id)
                                nodes.append(GraphNode(id=node_id, label=label, properties=col.properties))

                if node_ids:
                    edge_query = (
                        "MATCH (a)-[r]->(b) "
                        "WHERE a.id IN $node_ids OR b.id IN $node_ids "
                        "RETURN a.id, b.id, type(r), r"
                    )
                    edge_res = g.query(edge_query, {"node_ids": list(node_ids)})
                    edge_ids = set()
                    for row in edge_res.result_set:
                        src_id, dest_id, r_type, r = row
                        edge_id = r.properties.get("id") or f"{src_id}-{dest_id}-{r_type}"
                        if edge_id not in edge_ids:
                            edge_ids.add(edge_id)
                            edges.append(
                                GraphEdge(
                                    id=edge_id,
                                    source=src_id,
                                    target=dest_id,
                                    type=r_type,
                                    properties=r.properties,
                                )
                            )
            except Exception:
                pass
        else:
            g = self._graphs[graph_name]
            scored_nodes: list[tuple[int, GraphNode]] = []
            for node in g.nodes.values():
                haystack = " ".join([node.label, *[str(v) for v in node.properties.values()]])
                score = sum(2 for term in terms if term in node.label.lower())
                score += sum(1 for term in terms if term in haystack.lower())
                if score:
                    scored_nodes.append((score, node))
            scored_nodes.sort(key=lambda item: (-item[0], item[1].label, item[1].id))
            nodes = [item[1] for item in scored_nodes[:limit]]
            node_ids = {node.id for node in nodes}
            edges = [edge for edge in g.edges.values() if edge.source in node_ids or edge.target in node_ids]

        source_files = sorted({str(node.properties.get("source_file", "")) for node in nodes if node.properties.get("source_file")})
        answer_lines = [
            f"Found {len(nodes)} relevant nodes and {len(edges)} connected relationships.",
        ]
        if nodes:
            answer_lines.append(
                "Top matches: "
                + ", ".join(
                    f"{node.label}({node.properties.get('name') or node.properties.get('title') or node.id})"
                    for node in nodes[:3]
                )
            )
        else:
            answer_lines.append("No direct matches were found, so I returned the current graph schema instead.")
        
        graph = {
            "nodes": [NodeOut(id=node.id, label=node.label, properties=node.properties) for node in nodes],
            "edges": [EdgeOut(id=edge.id, source=edge.source, target=edge.target, type=edge.type, properties=edge.properties) for edge in edges],
        }
        return {
            "answer": " ".join(answer_lines),
            "cypher": cypher,
            "graph": graph,
            "matched_terms": terms,
            "source_files": source_files,
        }

    def execute_validated_query(
            self,
            cypher: str,
            graph_name: str
    ):
        """
        Validate query syntax before execution.
        """
        validate_cypher(cypher)

        if self.use_falkordb and self._falkordb is not None:
            g = self._falkordb.select_graph(graph_name)
            return g.query(cypher)

    ### Data ingestion

    def ingest_document(
        self,
        *,
        source_file: str,
        title: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        records: list[dict[str, Any]] | None = None,
        llm_extractor: Any | None = None,
        graph_name: str = "graph_rag",
    ) -> tuple[list[GraphNode], list[GraphEdge]]:
        """Ingest a document into the specified graph by chunking and doing LLM extraction if available."""
        metadata = metadata or {}
        nodes: list[GraphNode] = []
        edges: list[GraphEdge] = []
        
        document = self.merge_node(
            graph_name,
            "Document",
            {
                "name": title,
                "source_file": source_file,
                "content": content[:4000],
                **metadata,
            },
            node_id=_stable_id("Document", source_file, title),
        )
        nodes.append(document)
        
        for index, chunk in enumerate(self._chunk_text(content)):
            chunk_node = self.merge_node(
                graph_name,
                "Chunk",
                {
                    "name": f"{title}#{index + 1}",
                    "source_file": source_file,
                    "content": chunk,
                    "chunk_index": index,
                },
                node_id=_stable_id("Chunk", source_file, str(index), chunk[:80]),
            )
            nodes.append(chunk_node)
            edges.append(
                self.merge_edge(
                    graph_name,
                    document.id,
                    chunk_node.id,
                    "CONTAINS",
                    {"chunk_index": index},
                )
            )

            # Extract entities and relationships using LLM if available
            if llm_extractor and hasattr(llm_extractor, "is_available") and llm_extractor.is_available():
                try:
                    entities, relationships = llm_extractor.extract_entities_and_relationships(chunk)

                    # Create nodes for extracted entities
                    entity_id_map: dict[str, str] = {}  # Map entity names to node IDs
                    entity_name_to_canonical: dict[str, str] = {}
                    
                    for entity in entities:
                        canonical = entity.name.strip().lower()
                        entity_node = self.merge_node(
                            graph_name,
                            entity.entity_type,
                            {
                                "name": entity.name,
                                "source_file": source_file,
                                **entity.properties,
                            },
                            node_id=_stable_id(entity.entity_type, entity.name),
                        )
                        nodes.append(entity_node)
                        entity_id_map[entity.name] = entity_node.id
                        entity_name_to_canonical[canonical] = entity.name
                        
                        # Connect entity to chunk
                        edges.append(
                            self.merge_edge(
                                graph_name,
                                chunk_node.id,
                                entity_node.id,
                                "MENTIONS",
                                {"extraction_source": "llm"},
                            )
                        )

                    # Create edges for extracted relationships
                    for rel in relationships:
                        rel_source = rel.source.strip()
                        rel_target = rel.target.strip()
                        
                        # Match case-insensitively using the canonical names map
                        canonical_source = entity_name_to_canonical.get(rel_source.lower(), rel_source)
                        canonical_target = entity_name_to_canonical.get(rel_target.lower(), rel_target)
                        
                        source_id = entity_id_map.get(canonical_source)
                        if not source_id:
                            # Create a generic entity
                            entity_node = self.merge_node(
                                graph_name,
                                "Concept",
                                {
                                    "name": canonical_source,
                                    "source_file": source_file,
                                },
                                node_id=_stable_id("Concept", canonical_source),
                            )
                            nodes.append(entity_node)
                            entity_id_map[canonical_source] = entity_node.id
                            entity_name_to_canonical[canonical_source.lower()] = canonical_source
                            source_id = entity_node.id
                            
                        target_id = entity_id_map.get(canonical_target)
                        if not target_id:
                            # Create a generic entity
                            entity_node = self.merge_node(
                                graph_name,
                                "Concept",
                                {
                                    "name": canonical_target,
                                    "source_file": source_file,
                                },
                                node_id=_stable_id("Concept", canonical_target),
                            )
                            nodes.append(entity_node)
                            entity_id_map[canonical_target] = entity_node.id
                            entity_name_to_canonical[canonical_target.lower()] = canonical_target
                            target_id = entity_node.id

                        if source_id and target_id:
                            edges.append(
                                self.merge_edge(
                                    graph_name,
                                    source_id,
                                    target_id,
                                    rel.relationship_type,
                                    {"extraction_source": "llm", **rel.properties},
                                )
                            )
                except Exception as e:
                    import logging
                    logging.warning(f"LLM extraction failed for chunk: {e}")

        for index, record in enumerate(records or []):
            record_node = self.merge_node(
                graph_name,
                "Record",
                {
                    "name": f"{title}-row-{index + 1}",
                    "source_file": source_file,
                    **{f"field_{key}": value for key, value in record.items()},
                },
                node_id=_stable_id("Record", source_file, str(index), json.dumps(record, sort_keys=True, default=str)),
            )
            nodes.append(record_node)
            edges.append(
                self.merge_edge(
                    graph_name,
                    document.id,
                    record_node.id,
                    "HAS_RECORD",
                    {"row_index": index},
                )
            )
            
        self.register_file(graph_name, source_file, [node.id for node in nodes])
        return nodes, edges

    def ingest_tabular_document(
            self,
            *,
            source_file: str,
            title: str,
            records: list[dict[str, Any]],  # Pre-parsed rows from CSV/JSON
            schema: TableSchema,  # The configuration driving the graph shape
            metadata: dict[str, Any] | None = None,
            graph_name: str = "graph_rag",
    ) -> tuple[list[Any], list[Any]]:
        """Ingest generic tabular data, dynamically building nodes and relationships using a schema."""
        metadata = metadata or {}
        nodes: list[Any] = []
        edges: list[Any] = []

        # 1. Base Document Node
        document = self.merge_node(
            graph_name,
            "Document",
            {
                "name": title,
                "source_file": source_file,
                **metadata,
            },
            node_id=_stable_id("Document", source_file, title),
        )
        nodes.append(document)

        # Unpack schema configuration instructions
        primary_label = schema["primary_label"]
        id_col = schema["id_column"]
        name_col = schema["name_column"]
        cat_nodes_cfg = schema.get("categorical_nodes", {})
        rel_types_cfg = schema.get("relationship_types", {})

        # 2. Iterate through rows dynamically
        for index, record in enumerate(records):
            # Clean up record strings
            record = {k.strip(): v.strip() if isinstance(v, str) else v
                      for k, v in record.items() if v is not None}

            primary_id_val = str(record.get(id_col, f"row-{index}"))
            primary_name_val = str(record.get(name_col, f"Entity-{index}"))

            # 3. Create the Main Record Entity Node
            entity_node = self.merge_node(
                graph_name,
                primary_label,
                {
                    "name": primary_name_val,
                    "source_file": source_file,
                    **record  # Dumps all row metrics/raw data natively into the node properties
                },
                node_id=_stable_id(primary_label, primary_id_val),
            )
            nodes.append(entity_node)

            # Connect Document -> Entity Node
            edges.append(
                self.merge_edge(
                    graph_name, document.id, entity_node.id, "HAS_RECORD", {"row_index": index}
                )
            )

            # 4. Dynamically spin out categorical attribute nodes based on schema rules
            for col_name, target_label in cat_nodes_cfg.items():
                attr_value = record.get(col_name)

                # Check for valid, non-empty cells
                if attr_value and str(attr_value).lower() not in ["", "none", "nan", "null"]:
                    display_value = str(attr_value).strip()
                    canonical_id = re.sub(r'[^a-z0-9]', '', display_value.lower())

                    # Merge the Shared Attribute Node (e.g., Type: "Fire", or Department: "HR")
                    attr_node = self.merge_node(
                        graph_name,
                        target_label,
                        {"name": display_value},
                        node_id=_stable_id(target_label, canonical_id),
                    )

                    # Deduplicate nodes array tracking
                    if attr_node not in nodes:
                        nodes.append(attr_node)

                    # Fetch custom relationship name or fall back to generic "HAS_ATTRIBUTE"
                    rel_name = rel_types_cfg.get(col_name, "HAS_ATTRIBUTE")

                    # Draw edge from Primary Entity -> Shared Attribute Node
                    edges.append(
                        self.merge_edge(
                            graph_name,
                            entity_node.id,
                            attr_node.id,
                            rel_name,
                            {"source_column": col_name}
                        )
                    )

        self.register_file(graph_name, source_file, [node.id for node in nodes])
        return nodes, edges

    def _chunk_text(self, content: str, max_chars: int = 900) -> list[str]:
        paragraphs = [part.strip() for part in re.split(r"\n{2,}|\r\n{2,}", content) if part.strip()]
        chunks: list[str] = []
        current = ""
        for paragraph in paragraphs or [content.strip()]:
            if not paragraph:
                continue
            if len(paragraph) > max_chars:
                if current:
                    chunks.append(current.strip())
                    current = ""
                chunks.extend(paragraph[i : i + max_chars] for i in range(0, len(paragraph), max_chars))
                continue
            if len(current) + len(paragraph) + 2 > max_chars and current:
                chunks.append(current.strip())
                current = paragraph
            else:
                current = f"{current}\n\n{paragraph}".strip() if current else paragraph
        if current:
            chunks.append(current.strip())
        return chunks or [content[:max_chars].strip()]
