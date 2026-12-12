import { Pool } from "pg";

declare global {
  var __pgPool: Pool | undefined;
}

function getDatabaseUrl(): string {
  if (process.env.DATABASE_URL) {
    return process.env.DATABASE_URL;
  }
  const user = process.env.POSTGRES_USER || "bass";
  const password = process.env.POSTGRES_PASSWORD || "";
  const host = process.env.POSTGRES_HOST || "localhost";
  const port = process.env.POSTGRES_PORT || "5432";
  const db = process.env.POSTGRES_DB || "supermercados";
  const auth = password ? `${user}:${password}@` : `${user}@`;
  return `postgresql://${auth}${host}:${port}/${db}`;
}

export const pool =
  global.__pgPool ??
  new Pool({
    connectionString: getDatabaseUrl(),
    max: Number(process.env.PG_POOL_MAX || 25),
    idleTimeoutMillis: 30_000,
    connectionTimeoutMillis: 5_000,
    statement_timeout: 15_000,
  });

if (process.env.NODE_ENV !== "production") {
  global.__pgPool = pool;
}
