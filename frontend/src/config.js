// In production the API shares the site's hostname, so requests use relative URLs.
export const API_ORIGIN =
  import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? 'http://localhost:8000' : '');
