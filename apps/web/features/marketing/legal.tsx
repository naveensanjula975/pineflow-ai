import { Badge } from "@/components/ui/surface";

export function LegalPage({ title, sections }: { title: string; sections: [string, string][] }) {
  return (
    <main className="mx-auto max-w-3xl px-4 py-16 sm:px-6">
      <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
      <Badge tone="warning" className="mt-4">Draft: needs review by a lawyer before public launch</Badge>
      {sections.map(([heading, text]) => (
        <section key={heading} className="mt-8"><h2 className="text-lg font-semibold">{heading}</h2><p className="mt-2 text-base text-muted">{text}</p></section>
      ))}
    </main>
  );
}
