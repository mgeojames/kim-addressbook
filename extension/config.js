// The only settings the extension needs. Change them here, and keep the
// ATS address in manifest.json "permissions" the same (Firefox only lets the
// extension talk to the servers listed there).
const KIM_CONFIG = {
  // The ifa|NX server. The extension refuses to read pages from anywhere else.
  ifaOrigin: "https://ifanx.augen-franziskus.de",

  // The KIM address book app on the ATS server.
  // For local tests: "http://localhost:8890".
  apiUrl: "https://ats.augen-franziskus.de/kim",

  // Where staff report a missing recipient. The service sends its own value
  // (REPORT_EMAIL) with each answer; this is only used if it does not.
  reportEmail: "admin@ats.de",
};
