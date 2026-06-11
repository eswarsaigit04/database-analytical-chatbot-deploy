/**
 * Maps common database connection error codes and message patterns
 * to user-friendly explanations.
 *
 * Priority: first matching rule wins.
 * Each rule: { match } pattern tested against the raw error string,
 * { code } shown as the error label, { reason } shown as the explanation.
 */

export interface DBErrorInfo {
  code: string;
  reason: string;
}

interface ErrorRule {
  match: RegExp;
  code: string;
  reason: string;
}

const RULES: ErrorRule[] = [
  // ─────────────────────────────────────────────────────────────
  // Driver-specific errors (Prisma)
  // ─────────────────────────────────────────────────────────────
  {
    match: /p1000/i,
    code: "Prisma P1000",
    reason:
      "Authentication failed. Check the username, password, and database credentials.",
  },
  {
    match: /p1001/i,
    code: "Prisma P1001",
    reason:
      "Cannot reach the database server. Verify the host, port, firewall, and network connectivity.",
  },
  {
    match: /p1002/i,
    code: "Prisma P1002",
    reason:
      "The database server was reached but the connection timed out. The server may be overloaded or unreachable.",
  },

  // ─────────────────────────────────────────────────────────────
  // PostgreSQL
  // ─────────────────────────────────────────────────────────────
  {
    match: /password authentication failed/i,
    code: "PG Auth Failed",
    reason: "Wrong password. Check your credentials and try again.",
  },
  {
    match: /role.*does not exist/i,
    code: "PG Role Missing",
    reason:
      "The username doesn't exist on this PostgreSQL server. Verify the username.",
  },
  {
    match: /database.*does not exist/i,
    code: "PG DB Missing",
    reason:
      "Database not found. Check that the database name is correct and it has been created.",
  },
  {
    match: /permission denied for database/i,
    code: "PG Permission Denied",
    reason:
      "The user exists but does not have permission to access this database.",
  },
  {
    match: /too many clients already|remaining connection slots/i,
    code: "PG Connection Limit",
    reason:
      "The PostgreSQL server has reached its maximum number of allowed connections.",
  },
  {
    match: /ssl connection is required/i,
    code: "PG SSL Required",
    reason:
      "This PostgreSQL server requires an SSL/TLS connection. Enable SSL and try again.",
  },
  {
    match: /ssl.*off.*required|no pg_hba\.conf entry/i,
    code: "PG SSL / Host Auth",
    reason:
      "The server rejected the connection. This is often caused by SSL configuration issues or the host not being allowed in pg_hba.conf.",
  },
  {
    match: /pg.*connection.*refused|could not connect to server/i,
    code: "PG Connection Refused",
    reason:
      "Cannot reach the PostgreSQL server. The server may be down, the port may be wrong, or a firewall is blocking access.",
  },

  // ─────────────────────────────────────────────────────────────
  // MySQL
  // ─────────────────────────────────────────────────────────────
  {
    match: /1045|access denied for user/i,
    code: "MySQL 1045",
    reason:
      "Wrong username or password. Verify your credentials and that the user has permission to connect from this host.",
  },
  {
    match: /1049|unknown database/i,
    code: "MySQL 1049",
    reason:
      "Database not found. Check that the database name is spelled correctly and exists on the server.",
  },
  {
    match: /1044|access denied.*database/i,
    code: "MySQL 1044",
    reason:
      "The user does not have permission to access this database. Ask your administrator to grant access.",
  },
  {
    match: /1130|is not allowed to connect/i,
    code: "MySQL 1130",
    reason:
      "This host is not permitted to connect to the MySQL server. Check user host permissions.",
  },
  {
    match: /1129|host .* blocked/i,
    code: "MySQL 1129",
    reason:
      "The server temporarily blocked this host after too many failed connection attempts.",
  },
  {
    match: /2005|unknown.*server host/i,
    code: "MySQL 2005",
    reason:
      "Host not found. Check that the hostname or IP address is correct and reachable.",
  },
  {
    match: /2003|can't connect to mysql server/i,
    code: "MySQL 2003",
    reason:
      "Cannot connect to the MySQL server. The server may be down, the port may be incorrect, or a firewall may be blocking access.",
  },
  {
    match: /2013|lost connection to mysql/i,
    code: "MySQL 2013",
    reason:
      "The connection was lost while communicating with the server. The server may have restarted or timed out.",
  },
  {
    match: /packet bigger than|max_allowed_packet/i,
    code: "Packet Too Large",
    reason:
      "The request exceeded the server's max_allowed_packet setting.",
  },
  {
    match: /ssl.*required|ssl.*connection.*required/i,
    code: "MySQL SSL Required",
    reason:
      "This MySQL server requires SSL/TLS. Enable SSL and try again.",
  },

  // ─────────────────────────────────────────────────────────────
  // Cloud provider / whitelist issues
  // ─────────────────────────────────────────────────────────────
  {
    match: /ip.*not.*allowed|not whitelisted|ip address is not allowed/i,
    code: "IP Not Allowed",
    reason:
      "Your IP address is not allowed by the database provider. Add your IP to the allowlist or whitelist.",
  },

  // ─────────────────────────────────────────────────────────────
  // Network errors (Node.js / drivers)
  // ─────────────────────────────────────────────────────────────
  {
    match: /econnrefused/i,
    code: "Connection Refused",
    reason:
      "The server actively refused the connection. Verify that the database server is running and listening on the specified port.",
  },
  {
    match: /etimedout/i,
    code: "Connection Timeout",
    reason:
      "The connection attempt timed out. The host may be unreachable or blocked by a firewall.",
  },
  {
    match: /ehostunreach/i,
    code: "Host Unreachable",
    reason:
      "The target host cannot be reached. Verify the hostname, IP address, and network routing.",
  },
  {
    match: /econnreset|socket hang up/i,
    code: "Connection Reset",
    reason:
      "The remote server unexpectedly closed the connection.",
  },
  {
    match: /enotfound|getaddrinfo|name or service not known/i,
    code: "DNS Error",
    reason:
      "The hostname could not be resolved. Check for typos in the host address.",
  },
  {
    match: /network.*unreachable|no route to host/i,
    code: "Network Unreachable",
    reason:
      "The host cannot be reached from the current network. Verify connectivity and firewall rules.",
  },

  // ─────────────────────────────────────────────────────────────
  // TLS / SSL
  // ─────────────────────────────────────────────────────────────
  {
    match:
      /certificate verify failed|ssl.*handshake|tls.*handshake/i,
    code: "TLS Error",
    reason:
      "The SSL/TLS handshake failed. The server certificate may be invalid or incompatible.",
  },
  {
    match:
      /self signed certificate|unable to verify certificate|unable to verify the first certificate/i,
    code: "SSL Certificate Error",
    reason:
      "The SSL certificate could not be verified. You may need to provide a trusted certificate authority (CA) certificate.",
  },

  // ─────────────────────────────────────────────────────────────
  // Generic timeout
  // ─────────────────────────────────────────────────────────────
  {
    match: /timeout expired|connection timed out/i,
    code: "Timeout",
    reason:
      "The connection attempt timed out. Check that the server is reachable and responding.",
  },

  // ─────────────────────────────────────────────────────────────
  // Generic unreachable backend
  // ─────────────────────────────────────────────────────────────
  {
    match: /unable to reach the server/i,
    code: "Server Unreachable",
    reason:
      "Cannot reach the server. Verify the network connection and server availability.",
  },
];

/**
 * Returns a user-friendly { code, reason } for a raw error message.
 * Always returns a valid object — never null.
 */
export function friendlyDBError(raw: string): DBErrorInfo {
  if (raw) {
    for (const rule of RULES) {
      if (rule.match.test(raw)) {
        return { code: rule.code, reason: rule.reason };
      }
    }

    // Extract the first numeric error code from the message if present
    const numMatch = raw.match(/\b(\d{3,5})\b/);
    if (numMatch) {
      return { code: `ERR-${numMatch[1]}`, reason: raw };
    }
  }

  return { code: "DB-ERR", reason: raw || "An unknown database error occurred." };
}