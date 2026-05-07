import "./globals.css";
import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "rag-prod",
  description: "Production-grade RAG over arXiv ML/AI papers",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="font-sans">
        <header className="border-b border-border bg-panel/60 backdrop-blur">
          <div className="max-w-6xl mx-auto px-4 py-3 flex items-center justify-between">
            <Link href="/" className="font-mono text-accent text-lg">rag-prod</Link>
            <nav className="text-sm text-muted flex gap-5">
              <Link href="/" className="hover:text-text">chat</Link>
              <Link href="/admin" className="hover:text-text">admin</Link>
              <Link href="/admin/eval" className="hover:text-text">eval</Link>
              <Link href="/admin/ingest" className="hover:text-text">ingest</Link>
              <a href="/api/docs" target="_blank" rel="noreferrer" className="hover:text-text">api</a>
            </nav>
          </div>
        </header>
        <main className="max-w-6xl mx-auto px-4 py-6">{children}</main>
      </body>
    </html>
  );
}
