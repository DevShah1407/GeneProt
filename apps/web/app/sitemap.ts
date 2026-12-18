import type {MetadataRoute} from "next";

export default function sitemap(): MetadataRoute.Sitemap {
  const base = "https://geneprot.local";
  return [
    {url: `${base}/`, changeFrequency: "monthly", priority: 1},
    {url: `${base}/research`, changeFrequency: "monthly", priority: 0.8},
  ];
}
