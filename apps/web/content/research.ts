export type ResearchSection = {
  number: number;
  id: string;
  title: string;
  summary: string;
  paragraphs: string[];
  facts?: Array<{label: string; value: string}>;
};

export const paperSections: ResearchSection[] = [
  {
    number: 1,
    id: "executive-summary",
    title: "Executive Summary",
    summary: "A reviewed exploratory record, not a clinical conclusion.",
    paragraphs: [
      "The archived demonstration begins with 23 prepared variant records. Twenty-one SNVs received Carbon embedding-distance scores; two insertion representations remained visible but unscored. The notebook’s inclusive 70th-percentile rule selected seven genes, five rows were linked to significant GO terms, and two genes matched the retained DGIdb display.",
      "Every result remains provisional. Denominator changes describe computational filtering and data availability—not diagnostic confidence, pathogenicity, therapeutic response, or patient risk.",
    ],
    facts: [{label: "Input", value: "23"}, {label: "Scored", value: "21"}, {label: "Selected genes", value: "7"}, {label: "GO-linked rows", value: "5"}, {label: "DGIdb-matched genes", value: "2"}],
  },
  {
    number: 2,
    id: "scope",
    title: "Scope and Objectives",
    summary: "Variant-to-function evidence inspection with explicit boundaries.",
    paragraphs: [
      "GeneProt integrates classical annotation, sequence-embedding distance, over-representation analysis, and retained interaction summaries so each output can be traced to its analytical stage.",
      "The objective is reproducible review of an exploratory workflow. GeneProt is not diagnostic, does not recommend treatment, and must not be used to infer clinical actionability from an interaction name or model distance.",
    ],
  },
  {
    number: 3,
    id: "methods",
    title: "Data and Methods",
    summary: "Prepared VCF → context → annotation → embedding distance → enrichment → interactions.",
    paragraphs: [
      "The reviewed notebook combines a prepared VCF, reference-context extraction, SnpEff annotation, Carbon-500M embeddings, a coordinate join, Enrichr over-representation analysis, and DGIdb GraphQL retrieval. Live work is executed only by the Python worker and each stage records status and artifacts in SQLite.",
      "The archived input header indicates GRCh37 while a source table was labelled GRCh38. No silent relabelling or liftover is scientifically justified. The archive preserves the discrepancy; live uploads are rejected when declared and detected assembly evidence conflicts.",
      "The archived profile is immutable. The compatibility profile adds process safeguards such as bounded input, dependency checks, durable leases, idempotency, and real subprocess cancellation without changing the archived numerical results.",
    ],
  },
  {
    number: 4,
    id: "variant-landscape",
    title: "Variant Landscape",
    summary: "All 23 rows remain inspectable, including deferred insertion records.",
    paragraphs: [
      "The complete table—not the five-row presentation subset—is the default evidence surface. SnpEff impact, HGVS fields, alleles, coordinates, score availability, selection state, and source order remain separately represented.",
      "A score of 0.0000 is a computed value and is never rendered as missing. A null score means that the archived Carbon SNV stage did not evaluate that record. IDH1 p.Arg132His remains visible in the complete table even though it was excluded from the legacy subset.",
    ],
    facts: [{label: "High impact", value: "2"}, {label: "Moderate impact", value: "13"}, {label: "Low impact", value: "8"}, {label: "Unscored insertions", value: "2"}],
  },
  {
    number: 5,
    id: "embedding-distance",
    title: "Embedding-Distance Analysis",
    summary: "A within-run sequence representation difference, not a pathogenicity score.",
    paragraphs: [
      "For each scored SNV, the notebook subtracts the reference embedding from the alternate embedding and reports the L2 norm of that difference. Twenty-one embeddings of length 1,024 were produced. The archived score sum is 50.5183.",
      "Gene-level selection uses each gene’s maximum variant distance and an inclusive 70th-percentile cutoff of 2.6449. Seven genes meet that notebook rule. IDH1 p.Arg132His has distance 2.1921 and rank 11, below the archived cutoff.",
      "Distance is sensitive to context extraction, tokenizer behavior, pooling, model revision, and unmasked padding. It must not be relabelled as damage, severity, or clinical effect.",
    ],
  },
  {
    number: 6,
    id: "functional-enrichment",
    title: "Functional Enrichment",
    summary: "Over-representation results for the seven selected genes.",
    paragraphs: [
      "The notebook queries GO Biological Process 2023, GO Molecular Function 2023, and KEGG 2021 Human through Enrichr using the service’s default background. Fifteen displayed terms are retained; fourteen meet adjusted p < 0.05 and one does not.",
      "Five variant rows receive up to three significant GO terms through the notebook’s gene-to-pathway mapping. The tested-gene universe was not documented as a custom background, so the results remain exploratory and dependent on the historical service response.",
    ],
  },
  {
    number: 7,
    id: "interactions",
    title: "Drug–Gene Interactions",
    summary: "A retained database display, not evidence of treatment suitability.",
    paragraphs: [
      "The notebook queried DGIdb for GO-linked genes, recorded twelve underlying interactions, and retained five alphabetical names for each of two matched genes: KCNG2 and POLG.",
      "Only ten names remain available in the archived display. The two undisplayed raw records are not reconstructed. Database interaction records can represent many evidence types and do not establish efficacy, safety, indication, dose, or relevance to this sample.",
    ],
  },
  {
    number: 8,
    id: "integrated-interpretation",
    title: "Integrated Interpretation",
    summary: "A linked evidence thread with changing denominators kept visible.",
    paragraphs: [
      "The integrated view joins variant annotation, model distance, functional terms, and retained interaction names without collapsing their distinct evidence classes. The five-row legacy display has a score sum of 21.0923; it is a presentation subset, not the complete sample result.",
      "Associations are hypotheses for review. Low SnpEff impact with high embedding distance may motivate sequence-context investigation, but the archived workflow does not validate splicing, expression, protein function, phenotype, or therapeutic response.",
    ],
  },
  {
    number: 9,
    id: "limitations",
    title: "Limitations",
    summary: "Known issues remain adjacent to the evidence they qualify.",
    paragraphs: [
      "Key limitations include the assembly-label conflict; an extra coordinate subtraction in context extraction; unnormalized insertions; no reference-base assertion; unmasked token-mean pooling; environment-sensitive bfloat16 conversion; incomplete software and resource pinning; and use of a service-default enrichment background.",
      "External resources can change. Missing dependencies stop live stages explicitly. The application does not generate replacement science, fabricate interaction rows, or fall back to the archived demonstration when a live run fails.",
    ],
  },
  {
    number: 10,
    id: "conclusions",
    title: "Conclusions and Next Steps",
    summary: "Preserve the archive; validate scientific corrections separately.",
    paragraphs: [
      "The reviewed archive demonstrates a traceable multi-stage workflow and a useful interface problem: important records can disappear when changing denominators are not made explicit. GeneProt keeps complete and legacy views distinguishable.",
      "Next scientific work should independently pin resources, reconcile genome assembly, correct and validate context coordinates, normalize alleles, define the tested-gene background, retain raw interaction provenance, and compare model distance with orthogonal evidence. Those corrections belong in a new versioned scientific profile, not a silent frontend rewrite.",
    ],
  },
];

export const equations = [
  {name: "Variant embedding distance", expression: "ΔL₂(v) = ‖e_alt(v) − e_ref(v)‖₂"},
  {name: "Gene disruption", expression: "Disruption_gene = maxᵥ∈Variants(gene) ΔL₂(v)"},
  {name: "Hypergeometric tail", expression: "P(X ≥ k) = Σᵢ₌ₖ^min(n,K) [C(K,i) C(N−K,n−i)] / C(N,n)"},
  {name: "Displayed enrichment transform", expression: "y = −log₁₀(adjusted p + ε)"},
];

export const figures = [
  {number: 1, title: "Workflow and denominator lineage", description: "Archived figure description: prepared variants move through annotation, Carbon scoring, enrichment, and interaction retrieval while the denominator changes from 23 to 21 to 7 to 5 to 2."},
  {number: 2, title: "Impact and embedding-distance field", description: "Archived figure description: scored variants are positioned by source coordinate and embedding distance, with SnpEff impact as a separate categorical encoding."},
  {number: 3, title: "Gene-level disruption ranking", description: "Archived figure description: maximum distance per gene is ordered against the inclusive 2.6449 selection cutoff."},
  {number: 4, title: "Functional enrichment terms", description: "Archived figure description: fifteen terms are ordered by the retained service output; one adjusted p-value is outside 0.05 and five combined scores were unavailable in the reviewed table."},
  {number: 5, title: "Integrated evidence view", description: "Current accessible application view: variant, functional, and interaction records are linked by stable identifiers with adjacent data tables. It replaces no archived calculation."},
];

export const paperTables = [
  "Run identity and source state",
  "Input record accounting",
  "SnpEff impact distribution",
  "Complete variant-level results",
  "Carbon embedding metadata",
  "Ranked embedding-distance results",
  "Gene-level maximum distances",
  "Selection threshold accounting",
  "GO-linked legacy presentation rows",
  "Enrichment library summary",
  "Original archived artifact names",
  "Top fifteen enrichment terms",
  "DGIdb matched-gene summary",
  "Integrated retained display",
  "Known issues and interpretation boundaries",
].map((title, index) => ({number: index + 1, title}));

export const appendices = [
  {letter: "A", title: "Variant-level results", body: "The complete 23-row table, source order, score availability, ranks, and subset flags are available from the workspace and CSV export."},
  {letter: "B", title: "Enrichment results", body: "All fifteen recorded terms, libraries, overlaps, adjusted p-values, combined-score availability, and significance states remain inspectable."},
  {letter: "C", title: "Interaction evidence", body: "Two matched genes, twelve recorded interactions, ten retained display names, and the unavailable-raw-record boundary are stated separately."},
  {letter: "D", title: "Parameters and versions", body: "The archive records its scientific profile, notebook checksum, 21 × 1,024 embedding shape, cutoff, artifact names, and known dependency gaps."},
  {letter: "E", title: "Known issues and interpretation guide", body: "Terms such as input, scored, selected, GO-linked, matched, zero, null, archived, live, and provisional retain precise interface definitions."},
  {letter: "F", title: "Historical CNN experiment", body: "AUROC 0.6348 belongs to an earlier historical weak-label experiment. It is not a validation metric for the Carbon workflow or this application."},
];

export const references = [
  "Cingolani P. et al. SnpEff: a program for annotating and predicting the effects of single nucleotide polymorphisms. Fly, 2012.",
  "Bergstrom E.N. et al. SigProfilerMatrixGenerator: a tool for visualizing and exploring patterns of small mutational events. BMC Genomics, 2019.",
  "Chen E.Y. et al. Enrichr: interactive and collaborative HTML5 gene list enrichment analysis tool. BMC Bioinformatics, 2013.",
  "Kuleshov M.V. et al. Enrichr: a comprehensive gene set enrichment analysis web server 2016 update. Nucleic Acids Research, 2016.",
  "Freshour S.L. et al. Integration of the Drug–Gene Interaction Database (DGIdb 4.0) with open crowdsource efforts. Nucleic Acids Research, 2021.",
  "GeneProt Glioma Analysis v2 notebook and GeneProt Screening Report, reviewed archived project sources.",
];
