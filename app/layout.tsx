import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Student — Learn beyond the lecture",
  description: "Turn lectures into searchable, timestamped knowledge. Local-first AI learning workspace."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
