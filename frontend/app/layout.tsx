import "@fontsource-variable/hanken-grotesk/index.css";
import "@fontsource/instrument-serif/latin-400-italic.css";
import "@fontsource-variable/jetbrains-mono/index.css";
import "@fontsource/mukta/devanagari-400.css";
import "@fontsource/mukta/devanagari-600.css";
import "./globals.css";

export const metadata = { title: "KFSGuard - Know Your Loan Before You Take It", description: "Independent APR and KFS disclosure checks for Indian borrowers" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
