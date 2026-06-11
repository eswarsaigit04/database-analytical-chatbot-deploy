// ─── Database Utilities ───────────────────────────────────────────────────────

export interface ProviderInfo {
  name: string;
  /** Whether this is a known managed cloud provider (false = self-hosted/local) */
  managed: boolean;
}

/**
 * Ordered from most-specific to least-specific so that compound hostnames
 * (e.g. "...amazonaws.com.fly.io") resolve to the outermost provider.
 */
const PROVIDER_RULES: Array<{ pattern: RegExp; name: string; managed: boolean }> = [
  // --- Managed cloud providers ---
  { pattern: /aivencloud/i,                                name: "Aiven",            managed: true  },
  { pattern: /\.amazonaws\.com/i,                         name: "AWS RDS",          managed: true  },
  { pattern: /\.rds\.amazonaws\.com/i,                    name: "AWS RDS",          managed: true  },
  { pattern: /\.azure\.com|\.database\.windows\.net/i,    name: "Azure",            managed: true  },
  { pattern: /supabase\.(co|io|com)/i,                    name: "Supabase",         managed: true  },
  { pattern: /neon\.tech/i,                               name: "Neon",             managed: true  },
  { pattern: /planetscale\.com/i,                         name: "PlanetScale",      managed: true  },
  { pattern: /railway\.app/i,                             name: "Railway",          managed: true  },
  { pattern: /render\.com/i,                              name: "Render",           managed: true  },
  { pattern: /\.fly\.io|\.flycast/i,                      name: "Fly.io",           managed: true  },
  { pattern: /heroku/i,                                   name: "Heroku",           managed: true  },
  { pattern: /cockroachlabs\.cloud|cockroachdb/i,         name: "CockroachDB",      managed: true  },
  { pattern: /\.db\.ondigitalocean\.com|digitalocean/i,   name: "DigitalOcean",     managed: true  },
  { pattern: /cloudsql|sql\.googleapis\.com/i,            name: "Google Cloud SQL", managed: true  },
  { pattern: /tidbcloud\.com/i,                           name: "TiDB Cloud",       managed: true  },
  { pattern: /turso\.io|turso\.tech/i,                    name: "Turso",            managed: true  },
  { pattern: /xata\.(sh|io)/i,                            name: "Xata",             managed: true  },
  { pattern: /elephantsql\.com/i,                         name: "ElephantSQL",      managed: true  },
  { pattern: /clever-cloud\.com/i,                        name: "Clever Cloud",     managed: true  },
  { pattern: /scalingo\.io/i,                             name: "Scalingo",         managed: true  },
  { pattern: /vercel-storage\.com/i,                      name: "Vercel",           managed: true  },
  { pattern: /planetscale\.com/i,                         name: "PlanetScale",      managed: true  },

  // --- Local ---
  { pattern: /^localhost$|^127\.\d+\.\d+\.\d+$|^::1$/i,  name: "Local",            managed: false },
  // RFC-1918 private ranges
  { pattern: /^10\.\d+\.\d+\.\d+$/,                      name: "Self-hosted",      managed: false },
  { pattern: /^172\.(1[6-9]|2\d|3[01])\.\d+\.\d+$/,      name: "Self-hosted",      managed: false },
  { pattern: /^192\.168\.\d+\.\d+$/,                      name: "Self-hosted",      managed: false },
];

export function resolveProvider(host: string): ProviderInfo {
  if (!host) return { name: "—", managed: false };

  for (const rule of PROVIDER_RULES) {
    if (rule.pattern.test(host)) {
      return { name: rule.name, managed: rule.managed };
    }
  }

  return { name: "Self-hosted", managed: false };
}

/** Convenience wrapper — returns just the display name. */
export function inferProvider(host: string): string {
  return resolveProvider(host).name;
}
