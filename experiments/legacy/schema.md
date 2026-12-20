# Stage 1 Schema

Service: {
  repo_name: string,
  ecosystem: "npm" | "pip",
  direct_dependencies: [{ name, version }]
}

Advisory: {
  cve_id: string,
  severity: "low" | "medium" | "high" | "critical",
  affected_package: string,
  affected_versions: [string],
  fixed_version: string | null
}

ReachabilityRecord: {
  service: string,
  package: string,
  is_imported: boolean,
  evidence_file: string
}

PatchRecommendation: {
  service: string,
  upgrade_from: string,
  upgrade_to: string,
  reasons: [string]
}
