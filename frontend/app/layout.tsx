import "@fontsource-variable/hanken-grotesk/index.css";
import "@fontsource/instrument-serif/latin-400-italic.css";
import "@fontsource-variable/jetbrains-mono/index.css";
import "@fontsource/mukta/devanagari-400.css";
import "@fontsource/mukta/devanagari-600.css";
import "./globals.css";

// Favicon embedded as a data URI: the browser never makes a network request for it,
// so the "no requests while analysing" privacy guarantee stays exact.
const ICON = "data:image/svg+xml," + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">' +
  '<stop offset="0" stop-color="#7c5cff"/><stop offset="1" stop-color="#4b2bb8"/></linearGradient></defs>' +
  '<rect width="64" height="64" rx="14" fill="url(#g)"/><text x="32" y="43" font-family="Arial, Helvetica, sans-serif" ' +
  'font-size="30" font-weight="700" fill="#fff" text-anchor="middle">K₹</text></svg>');

export const metadata = { title: "KFSGuard - Know Your Loan Before You Take It", description: "Independent APR and KFS disclosure checks for Indian borrowers",
  icons: { icon: ICON } };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
