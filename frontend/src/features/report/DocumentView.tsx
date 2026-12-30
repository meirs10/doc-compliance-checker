import { useEffect, useRef, type ReactNode } from "react";
import { api, type Block, type Finding, type ParsedDocument } from "../../api";

/** A new object for every click, so clicking the same finding scrolls again. */
export type Focus = { blockId: string };

type Props = {
  runId: string;
  document: ParsedDocument;
  findings: Finding[];
  focus: Focus | null;
};

/** The document as it was read by the checker, not as Word displays it. */
export function DocumentView({ runId, document, findings, focus }: Props) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!focus) return;
    container.current
      ?.querySelector(`[data-block="${CSS.escape(focus.blockId)}"]`)
      ?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [focus]);

  const open = findings.filter((finding) => finding.status !== "dismissed");
  return (
    <div className="document" ref={container}>
      {document.blocks.map((block) => {
        const quotes = open.filter((f) => f.block_id === block.id).map((f) => f.quote ?? "");
        return (
          <div
            key={block.id}
            data-block={block.id}
            className={`block ${block.kind} ${quotes.length ? "flagged" : ""} ${
              block.id === focus?.blockId ? "focused" : ""
            }`}
          >
            {block.image_id && (
              <img src={api.imageUrl(runId, block.image_id)} alt="From the document" />
            )}
            {highlight(block, quotes)}
          </div>
        );
      })}
    </div>
  );
}

/** Marks the first quote found in the block. The block itself is always
 * outlined, so a finding stays visible when its quote does not match exactly. */
function highlight(block: Block, quotes: string[]): ReactNode {
  const quote = quotes.find((q) => q && block.text.includes(q));
  if (!quote) return block.text;
  const start = block.text.indexOf(quote);
  return (
    <>
      {block.text.slice(0, start)}
      <mark>{quote}</mark>
      {block.text.slice(start + quote.length)}
    </>
  );
}
