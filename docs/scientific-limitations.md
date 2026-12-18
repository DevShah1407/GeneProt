# Scientific limitations and interpretation boundary

GeneProt is an exploratory research interface. Its archived demonstration, live compatibility profile, charts, exports, and reports are provisional. They are not diagnostic, do not establish pathogenicity or patient risk, and do not recommend treatment.

## Preserved scientific profiles

`notebook-v2-archived` is the immutable reviewed record represented by the archived fixture. Its values are copied from reviewed outputs and remain explicitly labelled archived demonstration data.

`notebook-v2-compat` is the only live execution profile. It adds validation, durable state, dependency checks, process isolation, cancellation, retries, and artifact verification. It intentionally does not correct or reinterpret the archived calculations. Any coordinate normalization, pooling correction, background redesign, database-policy change, or other scientific correction requires a separately named, separately validated profile.

Every live result view and worker-produced report visibly warns that the coordinate defect and reference-build conflict are being preserved. Each stage writes a hashed provenance manifest containing the profile/version, upstream artifact identities, reference build, software/model/database versions, effective parameters, selected sample, timestamps, execution status, and dependency failures.

## Archived denominator changes

The reviewed demonstration changes denominator as work proceeds:

`23 input records → 21 scored SNVs → 7 selected genes → 5 GO-linked rows → 2 DGIdb-matched genes`

These counts describe filtering, supported variant types, mapping, and service availability. They are not increasing levels of confidence. The five-row integrated subset is not the complete sample result.

## Recorded issues retained without correction

1. The displayed input header reports GRCh37 while source-table coordinates were labelled GRCh38. No silent relabelling or liftover is justified.
2. The BioNumPy context expression performs an additional position subtraction. Archived coordinates and distances remain unchanged.
3. Two insertion representations are not reference-normalized and were not scored by the notebook Carbon SNV stage.
4. `IDH1 p.Arg132His` remains visible in the complete table at rank 11 with distance 2.1921, but it was excluded from the notebook's five-row GO-linked presentation subset.
5. Notebook software, SnpEff archive, Carbon model, and reference-resource revisions were not fully pinned in the reviewed material.
6. The Carbon stage did not assert that the extracted reference base matched the VCF REF allele.
7. Carbon embeddings used unmasked token-mean pooling after first-token removal.
8. Direct conversion of CUDA bfloat16 tensors to NumPy may vary by environment.
9. Enrichment used the service default background rather than a documented custom tested-gene universe.
10. The retained interaction display exposes ten names while the notebook recorded twelve underlying interaction records; unavailable raw rows are not reconstructed.

## Evidence-type boundaries

- SnpEff impact and consequence are annotation categories, not clinical classification.
- Embedding distance is an exploratory sequence-context difference, not a probability, pathogenicity score, or calibrated risk.
- The inclusive 2.6449 gene-selection cutoff belongs to this one archived within-sample analysis.
- Enrichment adjusted p-values depend on the submitted gene set, tested universe, service version, and multiple-testing method. A term is not a mechanism or diagnosis.
- DGIdb records aggregate heterogeneous database evidence. A drug name does not establish indication, efficacy, safety, dose, relevance to glioma, or suitability for this sample.
- Missing combined scores are rendered as “Not recorded,” never as numeric zero.
- The historical CNN AUROC 0.6348 belongs to a separate weak-label experiment and is not performance evidence for the Carbon-distance workflow.

## Archived versus live output

Every run and artifact carries a source state. `archived_demo` is read-only reviewed demonstration material; `live_run` is newly executed local work. A failed or unavailable live request must show its own failure. It may not use archived values, charts, exports, or reports as a silent substitute.

The new application CSV and printable report generators are interface functionality. They preserve reviewed filenames and column order where specified, but do not claim to be the original file bytes. Original notebook calculations and archived source material remain unchanged.

## Appropriate next scientific work

Scientific changes should begin with a versioned protocol and testable acceptance criteria: normalized variants, verified assembly/reference context, pinned model and database versions, an explicit tested-gene universe, calibrated evaluation data, and independent biological/clinical review. Those changes are outside this frontend integration.
