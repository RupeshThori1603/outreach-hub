"use client";

import * as React from "react";
import { RefreshCw, TrendingUp } from "lucide-react";
import { api } from "@/lib/api";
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

type RateStats = {
  sent: number;
  replies: number;
  positive: number;
  reply_rate: number;
  positive_rate: number;
};

type AnalyticsData = {
  window_days: number;
  overall: RateStats;
  by_source: Array<{ source: string } & RateStats>;
  by_channel: Array<{ channel: string } & RateStats>;
  by_variant: Array<{ variant: string } & RateStats>;
  by_score_band: Array<{ band: string } & RateStats>;
  weekly: Array<{ week_start: string; sent: number; replies: number; reply_rate: number }>;
  recommendation: string;
};

function pct(rate: number) {
  return `${(rate * 100).toFixed(1)}%`;
}

export default function AnalyticsPage() {
  const [days, setDays] = React.useState("30");
  const [data, setData] = React.useState<AnalyticsData | null>(null);
  const [loading, setLoading] = React.useState(true);

  const load = React.useCallback(() => {
    setLoading(true);
    api<AnalyticsData>(`/api/analytics?days=${days}`)
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, [days]);

  React.useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            Analytics
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Reply rate and positive-reply rate by source, channel, variant, and score band.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select value={days} onValueChange={setDays}>
            <SelectTrigger className="w-36">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="7">Last 7 days</SelectItem>
              <SelectItem value="30">Last 30 days</SelectItem>
              <SelectItem value="90">Last 90 days</SelectItem>
            </SelectContent>
          </Select>
          <Button variant="outline" onClick={load} disabled={loading}>
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>
      </div>

      {!data ? (
        <div className="text-sm text-slate-500 dark:text-slate-400">
          {loading ? "Loading analytics…" : "Could not load analytics."}
        </div>
      ) : (
        <>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <TrendingUp className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                Recommendation
              </CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-slate-700 dark:text-slate-300">
              {data.recommendation}
            </CardContent>
          </Card>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Messages Sent</CardDescription>
                <CardTitle className="text-2xl">{data.overall.sent}</CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Replies</CardDescription>
                <CardTitle className="text-2xl">{data.overall.replies}</CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Reply Rate</CardDescription>
                <CardTitle className="text-2xl">{pct(data.overall.reply_rate)}</CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Positive Reply Rate</CardDescription>
                <CardTitle className="text-2xl">{pct(data.overall.positive_rate)}</CardTitle>
              </CardHeader>
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <BreakdownCard
              title="By Source"
              emptyText="No contacted leads in this window."
              rows={data.by_source.map((r) => ({ label: r.source, ...r }))}
            />
            <BreakdownCard
              title="By Channel"
              emptyText="No contacted leads in this window."
              rows={data.by_channel.map((r) => ({ label: r.channel, ...r }))}
            />
            <BreakdownCard
              title="By Score Band"
              emptyText="No scored & contacted leads yet."
              rows={data.by_score_band.map((r) => ({ label: r.band, ...r }))}
            />
            <BreakdownCard
              title="By Draft Variant"
              emptyText="No sent draft variants yet."
              rows={data.by_variant.map((r) => ({ label: r.variant, ...r }))}
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Weekly Summary</CardTitle>
              <CardDescription>Sent volume and replies by week.</CardDescription>
            </CardHeader>
            <CardContent>
              {data.weekly.length === 0 ? (
                <p className="text-sm text-slate-500">No weekly data yet.</p>
              ) : (
                <div className="space-y-2">
                  {data.weekly.map((w) => (
                    <div
                      key={w.week_start}
                      className="flex items-center justify-between rounded-md border border-slate-200 px-3 py-2 text-sm dark:border-slate-800"
                    >
                      <span className="font-medium">Week of {w.week_start}</span>
                      <div className="flex items-center gap-4 text-xs text-slate-600 dark:text-slate-400">
                        <span>Sent: {w.sent}</span>
                        <span>Replies: {w.replies}</span>
                        <Badge variant="secondary">{pct(w.reply_rate)}</Badge>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}

function BreakdownCard({
  title,
  emptyText,
  rows,
}: {
  title: string;
  emptyText: string;
  rows: Array<{ label: string } & RateStats>;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-sm text-slate-500 dark:text-slate-400">{emptyText}</p>
        ) : (
          <div className="space-y-2">
            {rows.map((r) => (
              <div
                key={r.label}
                className="flex items-center justify-between rounded-md border border-slate-200 px-3 py-2 text-sm dark:border-slate-800"
              >
                <span className="font-medium">{r.label}</span>
                <div className="flex items-center gap-3 text-xs text-slate-600 dark:text-slate-400">
                  <span>{r.sent} sent</span>
                  <span>{r.replies} replies</span>
                  <Badge variant="secondary">{pct(r.reply_rate)}</Badge>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
