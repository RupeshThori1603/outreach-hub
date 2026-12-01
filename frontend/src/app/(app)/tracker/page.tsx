"use client";

import * as React from "react";
import { ExternalLink, MailCheck, RefreshCw, StickyNote } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";

type TrackerCard = {
  id: number;
  company: string;
  title: string;
  source: string;
  channel: string;
  stage: string;
  score: number | null;
  notes: string;
  stage_updated_at: string | null;
  contacted_at: string | null;
  replied_at: string | null;
  url: string;
};

type TrackerColumn = {
  key: string;
  cards: TrackerCard[];
};

const STAGE_LABELS: Record<string, string> = {
  drafted: "Drafted",
  sent: "Sent",
  replied: "Replied",
  call: "Call",
  trial_task: "Trial Task",
  won: "Won",
  closed: "Closed",
};

const STAGES = Object.keys(STAGE_LABELS);

export default function TrackerPage() {
  const [columns, setColumns] = React.useState<TrackerColumn[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [busyId, setBusyId] = React.useState<number | null>(null);
  const [editingNotesId, setEditingNotesId] = React.useState<number | null>(null);
  const [notesDraft, setNotesDraft] = React.useState("");
  const [checkingReplies, setCheckingReplies] = React.useState(false);
  const [feedback, setFeedback] = React.useState<string | null>(null);

  const load = React.useCallback(() => {
    setLoading(true);
    api<{ columns: TrackerColumn[] }>("/api/tracker")
      .then((res) => setColumns(res.columns))
      .catch(() => setColumns([]))
      .finally(() => setLoading(false));
  }, []);

  React.useEffect(() => {
    load();
  }, [load]);

  async function moveStage(leadId: number, stage: string) {
    setBusyId(leadId);
    setFeedback(null);
    try {
      await api(`/api/tracker/${leadId}`, { method: "POST", body: { stage } });
      load();
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : "Could not update stage.");
    } finally {
      setBusyId(null);
    }
  }

  async function saveNotes(leadId: number) {
    setBusyId(leadId);
    setFeedback(null);
    try {
      await api(`/api/tracker/${leadId}`, {
        method: "POST",
        body: { notes: notesDraft },
      });
      setEditingNotesId(null);
      load();
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : "Could not save notes.");
    } finally {
      setBusyId(null);
    }
  }

  async function checkReplies() {
    setCheckingReplies(true);
    setFeedback(null);
    try {
      const res = await api<{ checked?: number; replies?: number; detail?: string }>(
        "/api/gmail/check-replies",
        { method: "POST" }
      );
      setFeedback(
        res.detail ?? `Checked Gmail: ${res.replies ?? 0} new replies detected.`
      );
      load();
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : "Gmail reply check unavailable.");
    } finally {
      setCheckingReplies(false);
    }
  }

  const totalCards = columns.reduce((acc, col) => acc + col.cards.length, 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            Tracker
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Pipeline stages from drafted outreach to replies, calls, trial tasks, and won roles ({totalCards} active).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" onClick={checkReplies} disabled={checkingReplies}>
            <MailCheck className="h-4 w-4" />
            {checkingReplies ? "Checking…" : "Check Gmail replies"}
          </Button>
          <Button variant="outline" onClick={load} disabled={loading}>
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>
      </div>

      {feedback && (
        <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
          {feedback}
        </div>
      )}

      {loading && columns.length === 0 ? (
        <div className="text-sm text-slate-500 dark:text-slate-400">Loading board…</div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {columns.map((col) => (
            <Card key={col.key} className="flex flex-col">
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm font-semibold">
                    {STAGE_LABELS[col.key] ?? col.key}
                  </CardTitle>
                  <Badge variant="secondary">{col.cards.length}</Badge>
                </div>
                <CardDescription className="text-xs">
                  {col.cards.length === 0 ? "No leads in this stage" : `${col.cards.length} lead(s)`}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {col.cards.map((card) => (
                  <div
                    key={card.id}
                    className="rounded-md border border-slate-200 bg-slate-50/70 p-3 text-sm dark:border-slate-800 dark:bg-slate-900/60"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate font-medium text-slate-900 dark:text-slate-100">
                          {card.company || "Unknown company"}
                        </div>
                        <div className="truncate text-xs text-slate-500 dark:text-slate-400">
                          {card.title}
                        </div>
                      </div>
                      {card.url && (
                        <a
                          href={card.url}
                          target="_blank"
                          rel="noreferrer"
                          className="shrink-0 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                          title="Open original post"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      )}
                    </div>

                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      <Badge variant="outline" className="text-[11px]">
                        {card.source}
                      </Badge>
                      <Badge variant="secondary" className="text-[11px]">
                        {card.channel}
                      </Badge>
                      {card.score !== null && (
                        <Badge variant="secondary" className="text-[11px]">
                          Score {card.score}
                        </Badge>
                      )}
                    </div>

                    <div className="mt-2.5 flex items-center gap-2">
                      <Select
                        value={card.stage}
                        onValueChange={(v) => moveStage(card.id, v)}
                        disabled={busyId === card.id}
                      >
                        <SelectTrigger className="h-8 text-xs">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {STAGES.map((s) => (
                            <SelectItem key={s} value={s}>
                              {STAGE_LABELS[s]}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="h-8 px-2"
                        onClick={() => {
                          setEditingNotesId(editingNotesId === card.id ? null : card.id);
                          setNotesDraft(card.notes || "");
                        }}
                        title="Edit notes"
                      >
                        <StickyNote className="h-3.5 w-3.5" />
                      </Button>
                    </div>

                    {editingNotesId === card.id ? (
                      <div className="mt-2 space-y-2">
                        <Textarea
                          rows={2}
                          value={notesDraft}
                          onChange={(e) => setNotesDraft(e.target.value)}
                          placeholder="Add notes…"
                          className="text-xs"
                        />
                        <div className="flex justify-end gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            className="h-7 text-xs"
                            onClick={() => setEditingNotesId(null)}
                          >
                            Cancel
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            className="h-7 text-xs"
                            disabled={busyId === card.id}
                            onClick={() => saveNotes(card.id)}
                          >
                            Save
                          </Button>
                        </div>
                      </div>
                    ) : (
                      card.notes && (
                        <p className="mt-2 whitespace-pre-wrap text-xs text-slate-600 dark:text-slate-400">
                          {card.notes}
                        </p>
                      )
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
