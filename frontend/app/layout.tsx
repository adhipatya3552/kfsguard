import "./globals.css";
export const metadata = { title: "KFSGuard - Know Your Loan Before You Take It", description: "AI-powered loan transparency for Indian borrowers" };
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (<html lang="en"><body>{children}</body></html>);
}
