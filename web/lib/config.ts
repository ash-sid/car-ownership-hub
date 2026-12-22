/** Where the FastAPI service lives. Inside Compose this is http://api:8000. */
export const API_URL = process.env.API_URL ?? "http://localhost:8000";

/** Name of the httpOnly cookie that holds the bearer token. */
export const TOKEN_COOKIE = "carhub_token";
