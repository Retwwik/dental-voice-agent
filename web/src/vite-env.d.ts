/// <reference types="vite/client" />
/// <reference types="vite-plugin-pwa/react" />

interface ImportMetaEnv {
  /** The API, if it is on another subdomain, such as https://api.example.com. */
  readonly VITE_API_URL?: string
}
