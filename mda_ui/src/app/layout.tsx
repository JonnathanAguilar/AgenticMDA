import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Script from "next/script";

import { Providers } from "@/components/providers";
import { Navegacion } from "@/components/navegacion";

import "./globals.css";

// El tema de shadcn lee la tipografia de `--font-sans` (ver globals.css).
const geistSans = Geist({
  variable: "--font-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Agentic MDA",
  description:
    "Pipeline multi-agente NL → CIM → PIM → PSM → Código → Docker, en vivo.",
};

// Aplica el tema guardado antes de pintar, para que no parpadee. Va con `next/script`
// (beforeInteractive): un <script> en línea renderizado por React no se ejecuta y React 19 avisa.
const scriptAntiParpadeo = `(function(){try{var t=localStorage.getItem("mda-theme");var d=window.matchMedia("(prefers-color-scheme: dark)").matches;var isDark=t==="dark"||(!t||t==="system")&&d;if(isDark){document.documentElement.classList.add("dark");document.documentElement.style.colorScheme="dark";}else{document.documentElement.classList.remove("dark");document.documentElement.style.colorScheme="light";}}catch(e){}})();`;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="es"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
      suppressHydrationWarning
    >
      <head>
        <Script id="tema-anti-parpadeo" strategy="beforeInteractive">
          {scriptAntiParpadeo}
        </Script>
      </head>
      <body className="min-h-full bg-background font-sans text-foreground">
        <Providers>
          <div className="flex min-h-screen flex-col md:flex-row">
            <Navegacion />
            {/* Una página con `data-ancho="completo"` (la de una ejecución: grafo,
                diagramas) ensancha el contenedor. */}
            <main className="mx-auto w-full max-w-6xl min-w-0 flex-1 px-4 py-6 md:px-8 has-data-[ancho=completo]:max-w-[96rem]">
              {children}
            </main>
          </div>
        </Providers>
      </body>
    </html>
  );
}
