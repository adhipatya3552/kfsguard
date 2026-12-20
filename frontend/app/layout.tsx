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

// Link previews (WhatsApp, LinkedIn, X, Telegram). Only those services' servers fetch
// og.jpg; a visitor's browser never requests it, so no page behaviour changes.
const SITE = "https://kfsguard-adhipatya.vercel.app";
const SHARE_TITLE = "KFSGuard: Know your loan before you take it";
const SHARE_TEXT = "Check a loan's true yearly cost (APR) and what's missing from its Key Facts Statement. Free, private, works on your phone, in English and Hindi.";
// WhatsApp and LinkedIn show a square image as a small thumbnail beside the text
// (a wide image becomes a large banner), so og:image is the square logo.
// X keeps the wide banner, which suits its large card.
const SHARE_ICON = { url: "/og-square.png", width: 600, height: 600, type: "image/png", alt: "KFSGuard logo" };
const SHARE_IMAGE = { url: "/og.jpg", width: 1200, height: 630, type: "image/jpeg",
  alt: "KFSGuard: The rate says 18%. You pay 24.48%." };

export const metadata = { title: "KFSGuard - Know Your Loan Before You Take It", description: "Independent APR and KFS disclosure checks for Indian borrowers",
  icons: { icon: ICON },
  metadataBase: new URL(SITE),
  openGraph: { type: "website", url: "/", siteName: "KFSGuard", locale: "en_IN", title: SHARE_TITLE, description: SHARE_TEXT, images: [SHARE_ICON] },
  twitter: { card: "summary_large_image", title: SHARE_TITLE, description: SHARE_TEXT, images: [SHARE_IMAGE.url] } };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
