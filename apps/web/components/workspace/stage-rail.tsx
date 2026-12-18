import type {RunStage} from "@/lib/api";

const labels: Record<string, string> = {
  validate: "Validate input",
  mutation_context: "Mutation context",
  snpeff: "SnpEff annotation",
  carbon: "Carbon scoring",
  join: "Evidence join",
  enrichment: "Functional enrichment",
  interactions: "Drug interactions",
  report: "Report assembly",
};

export function StageRail({stages}: {stages: RunStage[]}) {
  return (
    <nav className="stage-rail" aria-label="Analysis stages">
      <span className="rail-title">Analysis stages</span>
      <ol>
        {stages.map((stage, index) => (
          <li className={`stage-${stage.status}`} key={stage.key}>
            <span className="stage-number">{String(index + 1).padStart(2, "0")}</span>
            <div>
              <strong>{labels[stage.key] ?? stage.key.replaceAll("_", " ")}</strong>
              <small>{stage.status.replaceAll("_", " ")}{stage.attemptCount > 1 ? ` · attempt ${stage.attemptCount}` : ""}</small>
            </div>
          </li>
        ))}
      </ol>
    </nav>
  );
}
