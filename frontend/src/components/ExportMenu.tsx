import * as Popover from "@radix-ui/react-popover";
import { Download, FileJson, FileSpreadsheet, FileText, ImageDown } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/primitives";

export interface ExportActions {
  csvUrl?: string;
  geojsonUrl?: string;
  onPng?: () => void | Promise<void>;
  onPdf?: () => void | Promise<void>;
}

export function ExportMenu({ csvUrl, geojsonUrl, onPng, onPdf }: ExportActions) {
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (key: string, fn?: () => void | Promise<void>) => {
    if (!fn) return;
    setBusy(key);
    try {
      await fn();
    } finally {
      setBusy(null);
    }
  };
  const item = "flex w-full items-center gap-2.5 rounded px-2.5 py-2 text-left text-[13px] text-ink-2 hover:bg-panel-2 hover:text-ink disabled:opacity-40";
  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <Button size="sm" variant="secondary" loading={!!busy}>
          {!busy && <Download className="size-3.5" />} Export
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="end" sideOffset={6} className="glass fade-in z-50 w-56 p-1">
          {csvUrl && (
            <a className={item} href={csvUrl} download>
              <FileSpreadsheet className="size-4 text-teal" /> CSV table
            </a>
          )}
          {geojsonUrl && (
            <a className={item} href={geojsonUrl} download>
              <FileJson className="size-4 text-teal" /> GeoJSON (with values)
            </a>
          )}
          {onPng && (
            <button className={item} onClick={() => run("png", onPng)}>
              <ImageDown className="size-4 text-accent" /> PNG map
            </button>
          )}
          {onPdf && (
            <button className={item} onClick={() => run("pdf", onPdf)}>
              <FileText className="size-4 text-accent" /> PDF analytical report
            </button>
          )}
          <div className="px-2.5 pb-1.5 pt-1 text-[10.5px] leading-snug text-muted">Exports carry the dataset label (demo / uploaded / official).</div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
