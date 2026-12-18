import Link from "next/link";

import {BrandLockup} from "@/components/brand-mark";
import {appendices, equations, figures, paperSections, paperTables, references} from "@/content/research";

export default function ResearchPage() {
  return (
    <main id="main-content" className="research-page">
      <header className="research-header">
        <Link className="brand-link" href="/"><BrandLockup /></Link>
        <div><span>RESEARCH RECORD / REV. 02</span><strong>Archived calculations unchanged</strong></div>
        <Link href="/workspace/archived-tcga-cs-6668-01a">Open evidence register ↗</Link>
      </header>
      <section className="research-hero">
        <div className="research-rail">METHODS / BOUNDARIES / SOURCES</div>
        <div>
          <p className="eyebrow">GeneProt reviewed research record</p>
          <h1>Research &amp;<br />Methods</h1>
          <p>A source-traceable account of the archived glioma demonstration, its calculations, changing denominators, and scientific limits.</p>
        </div>
        <aside><strong>Provisional research output</strong><p>GeneProt is not diagnostic and does not recommend treatment. Archived and live results remain distinct.</p></aside>
      </section>

      <div className="research-layout">
        <nav className="research-nav" aria-label="Research sections">
          <span>Contents</span>
          {paperSections.map((section) => <a key={section.id} href={`#${section.id}`}>{String(section.number).padStart(2, "0")} {section.title}</a>)}
          <a href="#appendices">A–F Appendices</a><a href="#references">References</a>
        </nav>
        <article className="research-article">
          {paperSections.map((section) => (
            <section className="paper-section" id={section.id} key={section.id}>
              <div className="paper-section-number">{String(section.number).padStart(2, "0")}</div>
              <div>
                <p className="eyebrow">Paper section {section.number}</p>
                <h2>{section.title}</h2>
                <p className="section-summary">{section.summary}</p>
                {section.paragraphs.map((paragraph) => <p key={paragraph}>{paragraph}</p>)}
                {section.facts ? <dl className="research-facts">{section.facts.map((fact) => <div key={fact.label}><dt>{fact.label}</dt><dd>{fact.value}</dd></div>)}</dl> : null}
                {section.number === 3 ? <div className="equation-register">{equations.map((equation) => <div key={equation.name}><span>{equation.name}</span><code>{equation.expression}</code></div>)}</div> : null}
              </div>
            </section>
          ))}

          <section className="research-supplement" aria-labelledby="figures-title">
            <p className="eyebrow">Visual record</p><h2 id="figures-title">Figures</h2>
            <div className="figure-register">{figures.map((figure) => <figure data-testid="paper-figure" key={figure.number}><span>FIG. {String(figure.number).padStart(2, "0")}</span><figcaption><strong>{figure.title}</strong><p>{figure.description}</p></figcaption></figure>)}</div>
          </section>

          <section className="research-supplement" aria-labelledby="tables-title">
            <p className="eyebrow">Reviewed tabular record</p><h2 id="tables-title">Tables</h2>
            <ol className="table-register">{paperTables.map((table) => <li key={table.number}><span>TABLE {String(table.number).padStart(2, "0")}</span><strong>{table.title}</strong></li>)}</ol>
          </section>

          <section className="research-supplement" id="appendices" aria-labelledby="appendices-title">
            <p className="eyebrow">Supporting record</p><h2 id="appendices-title">Appendices A–F</h2>
            <div className="appendix-register">{appendices.map((appendix) => <details key={appendix.letter}><summary><span>Appendix {appendix.letter}</span>{appendix.title}</summary><p>{appendix.body}</p></details>)}</div>
          </section>

          <section className="research-supplement" id="references">
            <p className="eyebrow">Source record</p><h2>References</h2>
            <ol className="references-list">{references.map((reference) => <li key={reference}>{reference}</li>)}</ol>
            <h2 className="acknowledgements-title">Acknowledgements</h2>
            <p>The archived demonstration draws on TCGA-derived sample material and the work of open scientific software and database maintainers. Mention does not imply clinical endorsement. The current interface preserves the reviewed notebook and paper as provisional source records.</p>
          </section>
        </article>
      </div>
      <footer className="research-footer"><BrandLockup /><span>END OF REVIEWED RECORD</span><Link href="/">Return to GeneProt</Link></footer>
    </main>
  );
}
