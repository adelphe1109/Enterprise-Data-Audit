import createClient from "openapi-fetch";
import type { paths } from "./schema";

// baseUrl vide → chemins relatifs. Les requêtes partent sur /api/* et
// sont prises par le proxy Vite → http://api:8000/api/*.
export const api = createClient<paths>({ baseUrl: "" });
