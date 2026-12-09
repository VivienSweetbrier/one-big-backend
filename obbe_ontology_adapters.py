"""One Big Backend — Canadian Ontology Pre-Emptive Tooling Suite (`obbe_ontology_adapters.py`).

"We're going to build their tools before they realize they can build them."

Provides three production-ready, zero-dependency adapters built on top of
`obbe_semantic_git.py` (Content-Addressed SHA-256 Merkle DAG + 3-Way Semantic Merge)
tailored to the exact technology stacks of Canada's top ontology and knowledge-graph
organizations:

1. `KuzuCypherUndoAdapter`:
   - Target Stack: KùzuDB (Waterloo), Sidian (Waterloo BIM/CAD Graphs), Isaacus (Blackstone Legal Graph).
   - What They Missed: Embedded Cypher property graphs have fast CSR storage for GraphRAG,
     but zero content-addressed SHA-256 commit history or automatic inverse-Cypher rollback
     generation when an LLM agent mutates nodes/edges.

2. `OboOwlCurieShieldAdapter`:
   - Target Stack: Winnipeg National Microbiology Lab (NML — IRIDA, GenEpiO, FoodOn),
     PhenoTips (Toronto — Human Phenotype Ontology HPO), BenchSci (Toronto Bio-Ontology),
     Schema App (Kitchener-Waterloo RDF/Schema.org).
   - What They Missed: Curated OBO/OWL/SHACL terms (e.g., `GENEPIO:0001153`, `FOODON:03301704`,
     `HP:0001250`) are routinely clobbered by free-text CSV imports or LLM normalizers.
     This adapter enforces CURIE + SHACL AST invariants during 3-way semantic merge.

3. `SupplyChainTwinWeibullShield`:
   - Target Stack: Kinaxis (Ottawa — Maestro Supply Chain Ontology), EMILI (Winnipeg Digital
     Agriculture & Prairie Grain Corridor), Cinchy (Toronto Enterprise Data Fabric).
   - What They Missed: Supply-chain digital twins fail when an operator or AI overwrites a
     heavy-tailed Weibull(k < 1) lead-time/queue buffer rule with a memoryless average (M/M/c fallacy).
"""
from typing import Dict, List, Optional, Tuple
import re

from obbe_semantic_git import (
    FormatSpecificNormalizer,
    SemanticCellAtom,
    SemanticGitEngine,
)

CURIE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*:[A-Za-z0-9_.\-]+$")

CANADIAN_ONTOLOGY_DIRECTORY = [
    {
        "hub": "Winnipeg, MB (Home Turf)",
        "company": "National Microbiology Lab (NML) / IRIDA / GenEpiO & FoodOn Consortium",
        "focus": "Genomic Epidemiology Ontology (GenEpiO), Farm-to-Fork FoodOn & DataHarmonizer",
        "blind_spot": "Multi-province lab CSV/TSV uploads silently overwrite strict OBO CURIEs (FOODON:/GENEPIO:) with unvalidated free text, breaking outbreak lineage graphs.",
        "our_prebuilt_tool": "OboOwlCurieShieldAdapter — SHA-256 CURIE & SHACL Invariant Guard + 1-Click Outbreak Graph Undo",
        "demo_ds_slug": "winnipeg-nml-genepio",
    },
    {
        "hub": "Winnipeg, MB (Home Turf)",
        "company": "EMILI (Enterprise Machine Intelligence & Learning Initiative) & Prairie Ag-Tech",
        "focus": "Digital Agriculture, Prairie Grain Elevator & Rail Corridor Supply-Chain Ontologies",
        "blind_spot": "Grain elevator & rail-car turnaround times are heavy-tailed (Weibull k < 1); static average overrides clobber corridor digital twins.",
        "our_prebuilt_tool": "SupplyChainTwinWeibullShield — Bayesian M/G/c Weibull Buffer Verifier + Ontology Rollback",
        "demo_ds_slug": "kinaxis-emili-twin",
    },
    {
        "hub": "Waterloo, ON",
        "company": "KùzuDB (Kùzu — UWaterloo Spinout)",
        "focus": "Embedded High-Performance Cypher Property Graph Database for GraphRAG & AI Agents",
        "blind_spot": "LLM agents writing Cypher mutations (`MERGE`/`SET`/`DELETE`) have no Git-like SHA-256 state tree or 1-click inverse Cypher rollback generator.",
        "our_prebuilt_tool": "KuzuCypherUndoAdapter — Content-Addressed Cypher Graph Time-Machine & Inverse Rollback Compiler",
        "demo_ds_slug": "kuzudb-cypher-graph",
    },
    {
        "hub": "Waterloo, ON",
        "company": "Sidian",
        "focus": "Industrial Engineering Knowledge Graphs (BIM Models, CAD Drawings, P&IDs -> Graph)",
        "blind_spot": "When an AI extraction pass overwrites a verified structural engineering tolerance formula with a hallucinated scalar, engineers need an atomic graph diff & undo.",
        "our_prebuilt_tool": "KuzuCypherUndoAdapter + Formula/Tolerance Clobber Shield",
        "demo_ds_slug": "kuzudb-cypher-graph",
    },
    {
        "hub": "Toronto, ON",
        "company": "PhenoTips (SickKids / U of T Spinout)",
        "focus": "Clinical Genomic Health Records powered by the Human Phenotype Ontology (HPO)",
        "blind_spot": "Clinicians and EHR sync pipelines editing HPO phenotype trees (`HP:0001250`) need tamper-evident SHA-256 clinical ontology audit trails and 1-click rollback.",
        "our_prebuilt_tool": "OboOwlCurieShieldAdapter (HPO Clinical Mode)",
        "demo_ds_slug": "winnipeg-nml-genepio",
    },
    {
        "hub": "Toronto, ON",
        "company": "BenchSci",
        "focus": "Preclinical Biomedical & Reagent Knowledge Graph (Antibodies, Cell Lines, Gene Ontologies)",
        "blind_spot": "Automated literature-mining pipelines mutating reagent-to-target ontology links without 3-way semantic conflict resolution.",
        "our_prebuilt_tool": "OboOwlCurieShieldAdapter + 3-Way Semantic Graph Merge",
        "demo_ds_slug": "winnipeg-nml-genepio",
    },
    {
        "hub": "Toronto, ON",
        "company": "Cinchy & ThinkData Works & Sametrica",
        "focus": "Enterprise Data Fabric / Dataware Networks, Metadata Catalogs & ESG Impact Ontologies",
        "blind_spot": "Cross-team collaborative tables where one department overwrites a shared derived metric formula with a hardcoded number.",
        "our_prebuilt_tool": "Universal 3-Way Semantic Merge + `[FORMULA_CLOBBERED]` Interceptor",
        "demo_ds_slug": "kinaxis-emili-twin",
    },
    {
        "hub": "Ottawa, ON",
        "company": "Kinaxis (Maestro Supply Chain Platform)",
        "focus": "Global Supply-Chain Digital Twin & Concurrent Planning Ontology",
        "blind_spot": "Planners or AI copilots overriding concurrent lead-time formulas during supply shocks without an atomic multi-node undo.",
        "our_prebuilt_tool": "SupplyChainTwinWeibullShield — Concurrent Ontology Rollback & Weibull Queue Guard",
        "demo_ds_slug": "kinaxis-emili-twin",
    },
    {
        "hub": "Kitchener-Waterloo & Vancouver",
        "company": "Schema App (KW) · Semantium Canada (Vancouver) · Isaacus (Blackstone Legal Graph)",
        "focus": "Enterprise RDF/OWL/Schema.org Automation, Visual Semantic Servers & Legal Ontologies",
        "blind_spot": "Schema drift when automated JSON-LD / RDF generators overwrite hand-curated legal or enterprise class restrictions.",
        "our_prebuilt_tool": "OBBE Semantic Git Engine (`obbe_semantic_git.py`)",
        "demo_ds_slug": "kuzudb-cypher-graph",
    },
]


class KuzuCypherUndoAdapter:
    """Pre-built Cypher / Property-Graph Undo & Inverse Transaction Compiler for KùzuDB / Sidian."""

    @staticmethod
    def from_cypher_triples(
        graph_name: str, triples: List[Dict[str, str]]
    ) -> Dict[str, SemanticCellAtom]:
        """Normalizes Cypher triples (subject, predicate, object, invariant_rule) into SemanticCellAtoms."""
        rows = []
        formulas = {}
        for t in triples:
            edge_id = t["edge_id"]
            rule = t.get("constraint_rule")
            rows.append(
                {
                    "Edge_ID": edge_id,
                    "Subject_Node": t["subject"],
                    "Relationship": t["predicate"],
                    "Object_Node": t["object"],
                    "Property_Val": t["property_val"],
                    "Cypher_Invariant": t.get("invariant_display", t["property_val"]),
                }
            )
            if rule:
                formulas[(edge_id, "Cypher_Invariant")] = rule
        return FormatSpecificNormalizer.from_table_rows(
            graph_name, rows, "Edge_ID", formulas
        )

    @staticmethod
    def _escape_cypher_string(value: object) -> str:
        """Escape a Cypher single-quoted string literal to block quote/comment injection."""
        s = "" if value is None else str(value)
        s = s.replace("\x00", "")
        s = s.replace("\\", "\\\\")
        s = s.replace("'", "\\'")
        s = s.replace("\r", "\\r").replace("\n", "\\n")
        return s

    @staticmethod
    def _escape_cypher_rel_type(rel_type: object) -> str:
        """Validate or safely backtick-escape a Cypher relationship type identifier."""
        s = "" if rel_type is None else str(rel_type).strip()
        if not s:
            return "REL"
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", s):
            return s
        safe = s.replace("\x00", "").replace("`", "``")
        return f"`{safe}`"

    @staticmethod
    def compile_parameterized_inverse_cypher_rollback(
        bad_state: Dict[str, SemanticCellAtom],
        target_clean_state: Dict[str, SemanticCellAtom],
    ) -> List[Tuple[str, Dict[str, str]]]:
        """Generate parameterized Cypher `(statement, params)` pairs to roll KùzuDB back
        from `bad_state` to `target_clean_state`, including DELETE of spurious rogue edges."""
        plan: List[Tuple[str, Dict[str, str]]] = []

        rows_clean: Dict[str, Dict[str, SemanticCellAtom]] = {}
        for atom in target_clean_state.values():
            rows_clean.setdefault(atom.row_key, {})[atom.col_key] = atom

        rows_bad: Dict[str, Dict[str, SemanticCellAtom]] = {}
        for atom in bad_state.values():
            rows_bad.setdefault(atom.row_key, {})[atom.col_key] = atom

        # 1. Remove rogue edges added in bad_state that do not exist in target_clean_state
        rogue_edges = sorted(set(rows_bad.keys()) - set(rows_clean.keys()))
        for edge_id in rogue_edges:
            plan.append(
                (
                    "MATCH ()-[r {edge_id: $edge_id}]->() DELETE r;",
                    {"edge_id": str(edge_id)},
                )
            )

        # 2. Restore mutated or deleted edges from target_clean_state
        touched_edges = set()
        for coord, clean_atom in target_clean_state.items():
            bad_atom = bad_state.get(coord)
            if bad_atom is None or bad_atom.sha256 != clean_atom.sha256:
                touched_edges.add(clean_atom.row_key)

        for edge_id in sorted(touched_edges):
            r = rows_clean.get(edge_id, {})
            subj = r["Subject_Node"].raw_value if "Subject_Node" in r else "n"
            pred = KuzuCypherUndoAdapter._escape_cypher_rel_type(
                r["Relationship"].raw_value if "Relationship" in r else "REL"
            )
            obj = r["Object_Node"].raw_value if "Object_Node" in r else "m"
            val = r["Property_Val"].raw_value if "Property_Val" in r else ""
            inv_atom = r.get("Cypher_Invariant")
            rule_str = inv_atom.formula_ast if (inv_atom and inv_atom.formula_ast) else ""
            plan.append(
                (
                    f"MERGE (a {{id: $subj}})-[r:{pred} {{edge_id: $edge_id}}]->(b {{id: $obj}}) "
                    "SET r.val = $val, r.invariant_ast = $invariant_ast;",
                    {
                        "subj": str(subj),
                        "edge_id": str(edge_id),
                        "obj": str(obj),
                        "val": str(val),
                        "invariant_ast": str(rule_str),
                    },
                )
            )
        return plan

    @staticmethod
    def compile_inverse_cypher_rollback(
        bad_state: Dict[str, SemanticCellAtom],
        target_clean_state: Dict[str, SemanticCellAtom],
    ) -> List[str]:
        """Generate safely escaped deterministic Cypher statements to roll KùzuDB back
        from `bad_state` to `target_clean_state`, including DELETE for rogue edges."""
        esc = KuzuCypherUndoAdapter._escape_cypher_string
        cypher_stmts: List[str] = []
        for stmt_template, params in KuzuCypherUndoAdapter.compile_parameterized_inverse_cypher_rollback(
            bad_state, target_clean_state
        ):
            rendered = re.sub(
                r"\$([A-Za-z_][A-Za-z0-9_]*)",
                lambda m: f"'{esc(params[m.group(1)])}'" if m.group(1) in params else m.group(0),
                stmt_template,
            )
            cypher_stmts.append(rendered)
        return cypher_stmts


class OboOwlCurieShieldAdapter:
    """Pre-built OBO Foundry / OWL CURIE & SHACL Shield for Winnipeg NML (GenEpiO/FoodOn) & PhenoTips (HPO)."""

    @staticmethod
    def validate_curie_or_shacl(term_value: str, shacl_formula: Optional[str]) -> Tuple[bool, str]:
        """Checks whether a biological/clinical ontology term preserves its OBO CURIE & SHACL rule."""
        if not CURIE_PATTERN.match(term_value.strip()):
            return (
                False,
                f"[CURIE_INVARIANT_CLOBBERED] '{term_value}' is not a valid OBO/OWL CURIE (expected prefix:id like GENEPIO:0001153, FOODON:03301704, or HP:0001250)",
            )
        if not shacl_formula:
            return (
                False,
                f"[SHACL_CONSTRAINT_DROPPED] Term '{term_value}' lost its SHACL/OWL validation rule AST",
            )
        return True, "VALID_OBO_CURIE_AND_SHACL"
