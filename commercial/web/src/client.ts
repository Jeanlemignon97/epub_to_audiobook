import createClient from "openapi-fetch";
import type { paths } from "./contract";

// Shared OpenAPI client for clients not using the web UI's error and upload helpers.
export function createReaderClient(
  origin: string,
  accessToken: () => Promise<string | undefined>,
) {
  const client = createClient<paths>({ baseUrl: origin });
  client.use({
    async onRequest({ request }) {
      const token = await accessToken();
      if (token) request.headers.set("Authorization", "Bearer " + token);
      return request;
    },
  });
  return client;
}
