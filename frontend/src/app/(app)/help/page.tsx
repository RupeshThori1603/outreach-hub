"use client";

import * as React from "react";
import { BookOpen, Search } from "lucide-react";
import { api } from "@/lib/api";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";

type HelpSection = {
  title: string;
  body: string;
  level: number;
};

type HelpData = {
  markdown: string;
  sections: HelpSection[];
  updated: string;
};

export default function HelpPage() {
  const [data, setData] = React.useState<HelpData | null>(null);
  const [query, setQuery] = React.useState("");

  React.useEffect(() => {
    api<HelpData>("/api/help")
      .then(setData)
      .catch(() => setData(null));
  }, []);

  const filtered = React.useMemo(() => {
    if (!data) return [];
    const q = query.trim().toLowerCase();
    if (!q) return data.sections;
    return data.sections.filter(
      (s) =>
        s.title.toLowerCase().includes(q) || s.body.toLowerCase().includes(q)
    );
  }, [data, query]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            <BookOpen className="h-6 w-6" /> Help &amp; User Manual
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Searchable guide rendered directly from USER_MANUAL.md.
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search manual…"
            className="pl-8"
          />
        </div>
      </div>

      {!data ? (
        <div className="text-sm text-slate-500 dark:text-slate-400">Loading manual…</div>
      ) : filtered.length === 0 ? (
        <div className="text-sm text-slate-500 dark:text-slate-400">
          No sections matched &ldquo;{query}&rdquo;.
        </div>
      ) : (
        <div className="space-y-4">
          {filtered.map((section, idx) => (
            <Card key={`${section.title}-${idx}`}>
              <CardHeader className="pb-2">
                <CardTitle className={section.level <= 2 ? "text-lg" : "text-base"}>
                  {section.title}
                </CardTitle>
              </CardHeader>
              {section.body && (
                <CardContent>
                  <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-slate-700 dark:text-slate-300">
                    {section.body}
                  </pre>
                </CardContent>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
