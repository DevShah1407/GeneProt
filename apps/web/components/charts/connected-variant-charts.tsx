"use client";

import {useState} from "react";

import type {VariantEvidence} from "@/lib/api";

import {ChromosomeDistribution} from "./chromosome-distribution";
import {GeneRanking} from "./gene-ranking";
import {ScoreScatter} from "./score-scatter";
import {SubstitutionSpectrum} from "./substitution-spectrum";

export function ConnectedVariantCharts({variants, initialVariantId, selectionCutoff}: {variants: VariantEvidence[]; initialVariantId?: string; selectionCutoff?: number}) {
  const [selectedVariantId, setSelectedVariantId] = useState(initialVariantId);
  const selected = variants.find((item) => item.variantId === selectedVariantId);
  return (
    <>
      <div className="chart-selection" role="status">
        <span>Evidence thread</span>
        <strong>{selected ? `${selected.gene ?? "Unassigned"} · chr${selected.chrom}:${selected.position}` : "Select a mark to connect views"}</strong>
      </div>
      <div className="chart-grid-layout">
        <ScoreScatter variants={variants} selectedVariantId={selectedVariantId} onSelectVariant={setSelectedVariantId} />
        <GeneRanking variants={variants} selectedVariantId={selectedVariantId} onSelectVariant={setSelectedVariantId} cutoff={selectionCutoff} />
        <ChromosomeDistribution variants={variants} selectedVariantId={selectedVariantId} onSelectVariant={setSelectedVariantId} />
        <SubstitutionSpectrum variants={variants} selectedVariantId={selectedVariantId} onSelectVariant={setSelectedVariantId} />
      </div>
    </>
  );
}
