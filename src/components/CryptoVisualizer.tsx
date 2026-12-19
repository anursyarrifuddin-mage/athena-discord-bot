import React, { useState, useMemo, useEffect, useRef } from 'react';

export interface VisualizerProps {
  algorithm: string;
  algoLabel: string;
  mode: 'encrypt' | 'decrypt';
  stageKey: string;
  options: Record<string, string | number>;
  stageInput: string;
  stageOutput: string;
  hasTrace: boolean;
  onUpdateOption?: (optName: string, optValue: string | number) => void;
}

const DEFAULT_ALPHA = 'abcdefghijklmnopqrstuvwxyz';
const MAX_RENDERED_CHIPS = 48;
const MAX_GRID_COLS = 48;
const CELL_W = 34;
const LABEL_W = 68;
const ROW_H = 36;

function mod(n: number, m: number): number {
  return ((n % m) + m) % m;
}

function gcd(a: number, b: number): number {
  let x = Math.abs(a);
  let y = Math.abs(b);
  while (y !== 0) {
    const t = y;
    y = x % y;
    x = t;
  }
  return x;
}

function modInverse(a: number, m: number): number | null {
  const normA = mod(a, m);
  for (let x = 1; x < m; x += 1) {
    if ((normA * x) % m === 1) return x;
  }
  return null;
}

interface SubContext {
  alphaChars: string[];
  lookup: Map<string, number>;
  caseStrategy: string;
  foreignChars: string;
}

function resolveSubContext(options: Record<string, string | number>): SubContext | null {
  const rawCase = String(options.case_strategy || 'maintain').trim().toLowerCase();
  const caseStrategy =
    rawCase === 'ignore' || rawCase === 'strict' ? rawCase : 'maintain';
  const rawForeign = String(options.foreign_chars || 'include').trim().toLowerCase();
  const foreignChars = rawForeign === 'ignore' ? 'ignore' : 'include';
  const rawAlpha =
    options.alphabet !== undefined ? String(options.alphabet) : DEFAULT_ALPHA;

  const seen = new Set<string>();
  const alphaChars: string[] = [];
  for (const ch of Array.from(rawAlpha)) {
    const norm = caseStrategy === 'strict' ? ch : ch.toLowerCase();
    if (!seen.has(norm)) {
      seen.add(norm);
      alphaChars.push(norm);
    }
  }
  if (alphaChars.length < 2) return null;

  const lookup = new Map<string, number>();
  alphaChars.forEach((c, idx) => lookup.set(c, idx));
  return { alphaChars, lookup, caseStrategy, foreignChars };
}

function formatCellSymbol(ch: string, caseStrategy: string): string {
  if (ch === ' ') return '␣';
  if (caseStrategy !== 'strict' && /^[a-z]$/.test(ch)) {
    return ch.toUpperCase();
  }
  return ch;
}

function applyDisplayCase(srcCh: string, dstCh: string, caseStrategy: string): string {
  if (dstCh === ' ') return '␣';
  if (caseStrategy === 'maintain' && /^[a-zA-Z]$/.test(dstCh)) {
    if (srcCh >= 'a' && srcCh <= 'z') return dstCh.toLowerCase();
    return dstCh.toUpperCase();
  }
  return formatCellSymbol(dstCh, caseStrategy);
}

function decodeEncodedBytes(raw: string, encoding: string): Uint8Array | null {
  const cleaned = raw.trim();
  if (!cleaned) return null;
  const enc = (encoding || 'base64').toLowerCase();
  try {
    if (enc === 'hex') {
      const hex = cleaned.replace(/\s+/g, '');
      if (hex.length % 2 !== 0 || !/^[0-9a-fA-F]+$/.test(hex)) return null;
      const out = new Uint8Array(hex.length / 2);
      for (let i = 0; i < out.length; i += 1) {
        out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
      }
      return out;
    }
    let std = cleaned;
    if (enc === 'base64url') {
      std = std.replace(/-/g, '+').replace(/_/g, '/');
      const pad = (4 - (std.length % 4)) % 4;
      std += '='.repeat(pad);
    }
    const bin = window.atob(std);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) {
      out[i] = bin.charCodeAt(i);
    }
    return out;
  } catch {
    return null;
  }
}

function parseXorKeyBytes(key: string, keyFormat: string): Uint8Array | null {
  const cleaned = key.trim();
  if (!cleaned) return null;
  const fmt = (keyFormat || 'auto').toLowerCase();
  if (fmt === 'hex' || (fmt === 'auto' && cleaned.toLowerCase().startsWith('0x'))) {
    const hexPart = cleaned.toLowerCase().startsWith('0x')
      ? cleaned.slice(2).trim()
      : cleaned.replace(/\s+/g, '');
    if (!hexPart || hexPart.length % 2 !== 0 || !/^[0-9a-fA-F]+$/.test(hexPart)) return null;
    const out = new Uint8Array(hexPart.length / 2);
    for (let i = 0; i < out.length; i += 1) {
      out[i] = parseInt(hexPart.slice(i * 2, i * 2 + 2), 16);
    }
    return out;
  }
  if (fmt === 'base64') {
    return decodeEncodedBytes(cleaned, 'base64');
  }
  return new TextEncoder().encode(key);
}

function toHexByte(b: number): string {
  return b.toString(16).toUpperCase().padStart(2, '0');
}

function toBinByte(b: number): string {
  const s = b.toString(2).padStart(8, '0');
  return `${s.slice(0, 4)} ${s.slice(4)}`;
}

function parsePermutationKey(key: string): { perm: number[]; headers: string[] } | null {
  const stripped = key.trim();
  if (!stripped) return null;
  const compact = stripped.replace(/\s+/g, '');

  if (compact.includes(',')) {
    const parts = compact.split(',').filter(Boolean);
    if (parts.length < 2 || !parts.every((p) => /^\d+$/.test(p))) return null;
    const perm = parts.map((p) => parseInt(p, 10));
    const expected = new Set(Array.from({ length: perm.length }, (_, i) => i + 1));
    if (perm.some((v) => !expected.delete(v)) || expected.size !== 0) return null;
    return { perm, headers: perm.map((_, i) => `K${i + 1}`) };
  }

  if (/^\d+$/.test(compact) && compact.length >= 2) {
    const digits = Array.from(compact).map((d) => parseInt(d, 10));
    const expected = new Set(Array.from({ length: digits.length }, (_, i) => i + 1));
    const copy = new Set(expected);
    if (digits.every((v) => copy.delete(v)) && copy.size === 0) {
      return { perm: digits, headers: digits.map((_, i) => `K${i + 1}`) };
    }
  }

  const chars = Array.from(stripped);
  if (chars.length < 2) return null;
  const ranked = chars
    .map((ch, idx) => ({ up: ch.toUpperCase(), idx }))
    .sort((a, b) => (a.up < b.up ? -1 : a.up > b.up ? 1 : a.idx - b.idx));
  const perm = new Array<number>(chars.length).fill(0);
  ranked.forEach((item, rank) => {
    perm[item.idx] = rank + 1;
  });
  return {
    perm,
    headers: chars.map((c) => (c === ' ' ? '␣' : c.toUpperCase())),
  };
}

interface TableStep {
  pos: number;
  srcDisplay: string;
  dstDisplay: string;
  colIndex: number;
  tableIndex: number;
  detailLabel: string;
}

interface ShiftStep {
  pos: number;
  srcDisplay: string;
  dstDisplay: string;
  srcIdx: number;
  dstIdx: number;
  shiftBadge: string;
  chipMid: string;
}

function TwoRowTableVisualizer({
  alphaChars,
  cipherTables,
  tableLabels,
  steps,
  mode,
  subtitle,
  badgeText,
  hasInputText,
}: {
  alphaChars: string[];
  cipherTables: string[][];
  tableLabels?: string[];
  steps: TableStep[];
  mode: 'encrypt' | 'decrypt';
  subtitle: string;
  badgeText?: string;
  hasInputText: boolean;
}) {
  const [selectedStep, setSelectedStep] = useState(0);
  const [manualTable, setManualTable] = useState(0);
  const [showAllChips, setShowAllChips] = useState(false);
  const scrollWrapRef = useRef<HTMLDivElement>(null);

  const safeStepIdx = steps.length > 0 ? Math.min(selectedStep, steps.length - 1) : -1;
  const activeStep = safeStepIdx >= 0 ? steps[safeStepIdx] : null;
  const activeTableIdx = activeStep
    ? Math.min(activeStep.tableIndex, cipherTables.length - 1)
    : Math.min(manualTable, cipherTables.length - 1);
  const activeCipherRow = cipherTables[activeTableIdx] || alphaChars;

  useEffect(() => {
    if (!activeStep || !scrollWrapRef.current) return;
    const wrap = scrollWrapRef.current;
    if (wrap.scrollWidth <= wrap.clientWidth) return;
    const targetX = LABEL_W + activeStep.colIndex * CELL_W;
    const desired = Math.max(0, targetX - wrap.clientWidth / 2 + CELL_W);
    wrap.scrollTo({ left: desired, behavior: 'smooth' });
  }, [activeStep]);

  const totalWidth = LABEL_W + alphaChars.length * CELL_W;
  const visibleSteps = showAllChips ? steps : steps.slice(0, MAX_RENDERED_CHIPS);
  const colCenterX = activeStep ? LABEL_W + activeStep.colIndex * CELL_W + CELL_W / 2 : 0;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">{subtitle}</p>
        <div className="flex flex-wrap items-center gap-1.5">
          {badgeText && (
            <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
              {badgeText}
            </span>
          )}
          {cipherTables.length > 1 &&
            cipherTables.map((_, tIdx) => {
              const isAct = tIdx === activeTableIdx;
              return (
                <button
                  key={`tbl-tab-${tIdx}`}
                  type="button"
                  onClick={() => {
                    setManualTable(tIdx);
                    const firstWithTbl = steps.findIndex((s) => s.tableIndex === tIdx);
                    if (firstWithTbl >= 0) setSelectedStep(firstWithTbl);
                  }}
                  className={`crypto-focus font-mono text-[11px] min-h-[44px] px-3 rounded-lg border transition-colors ${
                    isAct
                      ? 'bg-[#4C2365] border-[#C4A4DA]/60 text-[#F7F2FC] font-semibold'
                      : 'bg-[#09080D] border-[#9E7EB5]/20 text-[#ABA0B8] hover:text-[#F7F2FC]'
                  }`}
                >
                  {tableLabels?.[tIdx] || `K${tIdx + 1}`}
                </button>
              );
            })}
        </div>
      </div>

      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 space-y-2.5">
        <div className="text-[11.5px] text-[#ABA0B8]">
          {steps.length > 0
            ? 'Pilih atau arahkan kursor ke chip karakter di bawah untuk menggerakkan panah substitusi:'
            : hasInputText
              ? 'Tidak ada karakter input yang cocok dengan Alphabet aktif pada tahap ini.'
              : 'Tabel substitusi kunci aktif. Ketik teks pada panel Data Input untuk melihat pemetaan per huruf.'}
        </div>

        <div
          ref={scrollWrapRef}
          data-lenis-prevent
          className="crypto-scroll overflow-x-auto pb-1"
        >
          <div
            className="relative select-none"
            style={{ width: `${totalWidth}px`, minHeight: `${ROW_H * 2}px` }}
          >
            <div className="flex border border-[#9E7EB5]/20 rounded-t-lg overflow-hidden">
              <div
                className="shrink-0 flex items-center justify-center bg-[#120F18] border-r border-[#9E7EB5]/20 font-mono text-[11px] font-semibold text-[#ABA0B8]"
                style={{ width: `${LABEL_W}px`, height: `${ROW_H}px` }}
              >
                Asli
              </div>
              {alphaChars.map((ch, cIdx) => {
                const isSelectedCol = activeStep?.colIndex === cIdx;
                const isTarget = isSelectedCol && mode === 'decrypt';
                const isSource = isSelectedCol && mode === 'encrypt';
                return (
                  <div
                    key={`asli-${cIdx}`}
                    style={{ width: `${CELL_W}px`, height: `${ROW_H}px` }}
                    className={`shrink-0 flex items-center justify-center font-mono text-xs border-r last:border-r-0 border-[#9E7EB5]/15 transition-colors ${
                      isTarget
                        ? 'bg-[#6F3896] text-white font-bold ring-1 ring-inset ring-[#E9D5FF]'
                        : isSource
                          ? 'bg-[#261C35] text-[#F7F2FC] font-bold ring-1 ring-inset ring-[#C4A4DA]'
                          : 'bg-[#0E0C14] text-[#F7F2FC]'
                    }`}
                  >
                    {ch}
                  </div>
                );
              })}
            </div>

            <div className="flex border-x border-b border-[#9E7EB5]/20 rounded-b-lg overflow-hidden">
              <div
                className="shrink-0 flex items-center justify-center bg-[#120F18] border-r border-[#9E7EB5]/20 font-mono text-[11px] font-semibold text-[#C4A4DA]"
                style={{ width: `${LABEL_W}px`, height: `${ROW_H}px` }}
              >
                {cipherTables.length > 1 ? `Sandi K${activeTableIdx + 1}` : 'Sandi'}
              </div>
              {activeCipherRow.map((ch, cIdx) => {
                const isSelectedCol = activeStep?.colIndex === cIdx;
                const isTarget = isSelectedCol && mode === 'encrypt';
                const isSource = isSelectedCol && mode === 'decrypt';
                return (
                  <div
                    key={`sandi-${cIdx}`}
                    style={{ width: `${CELL_W}px`, height: `${ROW_H}px` }}
                    className={`shrink-0 flex items-center justify-center font-mono text-xs border-r last:border-r-0 border-[#9E7EB5]/15 transition-colors ${
                      isTarget
                        ? 'bg-[#6F3896] text-white font-bold ring-1 ring-inset ring-[#E9D5FF]'
                        : isSource
                          ? 'bg-[#261C35] text-[#F7F2FC] font-bold ring-1 ring-inset ring-[#C4A4DA]'
                          : 'bg-[#09080D] text-[#C4A4DA]'
                    }`}
                  >
                    {ch}
                  </div>
                );
              })}
            </div>

            {activeStep && (
              <svg
                width={totalWidth}
                height={ROW_H * 2}
                viewBox={`0 0 ${totalWidth} ${ROW_H * 2}`}
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 z-10"
              >
                {mode === 'encrypt' ? (
                  <g>
                    <path
                      d={`M ${colCenterX + 7} ${ROW_H * 0.52} Q ${colCenterX + 16} ${ROW_H} ${colCenterX + 8} ${ROW_H * 1.46}`}
                      fill="none"
                      stroke="#F7F2FC"
                      strokeWidth="2.2"
                      strokeLinecap="round"
                    />
                    <polygon
                      points={`${colCenterX + 6},${ROW_H * 1.56} ${colCenterX + 13},${ROW_H * 1.38} ${colCenterX + 4},${ROW_H * 1.38}`}
                      fill="#F7F2FC"
                    />
                  </g>
                ) : (
                  <g>
                    <path
                      d={`M ${colCenterX + 7} ${ROW_H * 1.48} Q ${colCenterX + 16} ${ROW_H} ${colCenterX + 8} ${ROW_H * 0.54}`}
                      fill="none"
                      stroke="#F7F2FC"
                      strokeWidth="2.2"
                      strokeLinecap="round"
                    />
                    <polygon
                      points={`${colCenterX + 6},${ROW_H * 0.44} ${colCenterX + 13},${ROW_H * 0.62} ${colCenterX + 4},${ROW_H * 0.62}`}
                      fill="#F7F2FC"
                    />
                  </g>
                )}
              </svg>
            )}
          </div>
        </div>
      </div>

      {visibleSteps.length > 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-2">
            {visibleSteps.map((st, idx) => {
              const isSelected = idx === safeStepIdx;
              return (
                <button
                  key={`tbl-chip-${idx}`}
                  type="button"
                  aria-pressed={isSelected}
                  onMouseEnter={() => setSelectedStep(idx)}
                  onFocus={() => setSelectedStep(idx)}
                  onClick={() => setSelectedStep(idx)}
                  className={`crypto-focus min-h-[48px] px-3 py-1.5 rounded-xl border text-center transition-all ${
                    isSelected
                      ? 'bg-[#1D1628] border-[#F7F2FC] shadow-[0_0_0_1px_rgba(247,242,252,0.35)]'
                      : 'bg-[#0C0A12] border-[#9E7EB5]/20 hover:border-[#C4A4DA]/45'
                  }`}
                >
                  <span className="block font-mono text-[11px] text-[#ABA0B8]">
                    {st.srcDisplay} ({st.detailLabel})
                  </span>
                  <span className="block font-mono text-xs font-bold text-[#C4A4DA] mt-0.5">
                    {st.dstDisplay}
                  </span>
                </button>
              );
            })}
          </div>

          {steps.length > MAX_RENDERED_CHIPS && (
            <button
              type="button"
              onClick={() => setShowAllChips((v) => !v)}
              className="crypto-focus min-h-[44px] px-2 inline-flex items-center font-mono text-xs text-[#C4A4DA] hover:text-[#F7F2FC] underline underline-offset-2"
            >
              {showAllChips
                ? `Ringkas tampilan (${MAX_RENDERED_CHIPS} karakter pertama)`
                : `Tampilkan semua ${steps.length} karakter`}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function AlphabetArcVisualizer({
  alphaChars,
  steps,
  subtitle,
  badgeText,
  hasInputText,
}: {
  alphaChars: string[];
  steps: ShiftStep[];
  subtitle: string;
  badgeText?: string;
  hasInputText: boolean;
}) {
  const [selectedStep, setSelectedStep] = useState(0);
  const [showAllChips, setShowAllChips] = useState(false);
  const scrollWrapRef = useRef<HTMLDivElement>(null);

  const safeStepIdx = steps.length > 0 ? Math.min(selectedStep, steps.length - 1) : -1;
  const activeStep = safeStepIdx >= 0 ? steps[safeStepIdx] : null;

  useEffect(() => {
    if (!activeStep || !scrollWrapRef.current) return;
    const wrap = scrollWrapRef.current;
    if (wrap.scrollWidth <= wrap.clientWidth) return;
    const midIdx = (activeStep.srcIdx + activeStep.dstIdx) / 2;
    const targetX = LABEL_W + midIdx * CELL_W;
    const desired = Math.max(0, targetX - wrap.clientWidth / 2 + CELL_W);
    wrap.scrollTo({ left: desired, behavior: 'smooth' });
  }, [activeStep]);

  const ARC_TOP_PAD = 48;
  const totalWidth = LABEL_W + alphaChars.length * CELL_W;
  const visibleSteps = showAllChips ? steps : steps.slice(0, MAX_RENDERED_CHIPS);

  let arcPath = '';
  let arrowPoints = '';
  let badgeX = 0;
  let badgeY = 14;

  if (activeStep) {
    const startX = LABEL_W + activeStep.srcIdx * CELL_W + CELL_W / 2;
    const endX = LABEL_W + activeStep.dstIdx * CELL_W + CELL_W / 2;
    const baseY = ARC_TOP_PAD + 2;

    if (activeStep.srcIdx === activeStep.dstIdx) {
      arcPath = `M ${startX - 7} ${baseY} C ${startX - 18} ${baseY - 28}, ${startX + 18} ${baseY - 28}, ${startX + 7} ${baseY - 3}`;
      arrowPoints = `${startX + 7},${baseY + 1} ${startX + 12},${baseY - 8} ${startX + 3},${baseY - 7}`;
      badgeX = startX;
      badgeY = baseY - 31;
    } else {
      const dist = Math.abs(endX - startX);
      const lift = Math.min(36, Math.max(20, 16 + dist * 0.045));
      const ctrlX = (startX + endX) / 2;
      const ctrlY = baseY - lift * 1.45;
      arcPath = `M ${startX} ${baseY} Q ${ctrlX} ${ctrlY} ${endX} ${baseY - 3}`;
      const dir = endX > startX ? 1 : -1;
      arrowPoints = `${endX},${baseY + 1} ${endX - dir * 7},${baseY - 7} ${endX + dir * 2},${baseY - 9}`;
      badgeX = ctrlX;
      badgeY = baseY - lift * 0.92 - 9;
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">{subtitle}</p>
        {badgeText && (
          <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
            {badgeText}
          </span>
        )}
      </div>

      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 space-y-2">
        <div className="text-[11.5px] text-[#ABA0B8]">
          {steps.length > 0
            ? 'Pilih atau arahkan kursor ke chip huruf di bawah untuk melihat lompatan pergeseran pada pita alfabet:'
            : hasInputText
              ? 'Tidak ada karakter input yang cocok dengan Alphabet aktif pada tahap ini.'
              : 'Pita alfabet aktif. Ketik teks pada panel Data Input untuk melihat lompatan per huruf.'}
        </div>

        <div
          ref={scrollWrapRef}
          data-lenis-prevent
          className="crypto-scroll overflow-x-auto pb-1"
        >
          <div
            className="relative select-none"
            style={{ width: `${totalWidth}px`, paddingTop: `${ARC_TOP_PAD}px` }}
          >
            {activeStep && (
              <>
                <svg
                  width={totalWidth}
                  height={ARC_TOP_PAD + ROW_H}
                  viewBox={`0 0 ${totalWidth} ${ARC_TOP_PAD + ROW_H}`}
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-0 z-10"
                >
                  <path
                    d={arcPath}
                    fill="none"
                    stroke="#F7F2FC"
                    strokeWidth="2.1"
                    strokeLinecap="round"
                  />
                  <polygon points={arrowPoints} fill="#F7F2FC" />
                </svg>

                <div
                  aria-hidden="true"
                  style={{
                    left: `${Math.max(36, Math.min(totalWidth - 36, badgeX))}px`,
                    top: `${Math.max(2, badgeY)}px`,
                  }}
                  className="pointer-events-none absolute z-20 -translate-x-1/2 px-2 py-0.5 rounded-full bg-[#120F18] border border-[#F7F2FC]/85 font-mono text-[10.5px] font-bold text-[#F7F2FC] whitespace-nowrap shadow-[0_4px_14px_rgba(0,0,0,0.75)]"
                >
                  {activeStep.shiftBadge}
                </div>
              </>
            )}

            <div className="flex border border-[#9E7EB5]/20 rounded-lg overflow-hidden">
              <div
                className="shrink-0 flex items-center justify-center bg-[#120F18] border-r border-[#9E7EB5]/20 font-mono text-[11px] font-semibold text-[#ABA0B8]"
                style={{ width: `${LABEL_W}px`, height: `${ROW_H}px` }}
              >
                Alfabet
              </div>
              {alphaChars.map((ch, idx) => {
                const isSrc = activeStep?.srcIdx === idx;
                const isDst = activeStep?.dstIdx === idx;
                return (
                  <div
                    key={`arc-alpha-${idx}`}
                    style={{ width: `${CELL_W}px`, height: `${ROW_H}px` }}
                    className={`shrink-0 flex items-center justify-center font-mono text-xs border-r last:border-r-0 border-[#9E7EB5]/15 transition-colors ${
                      isDst
                        ? 'bg-[#6F3896] text-white font-bold ring-1 ring-inset ring-[#E9D5FF]'
                        : isSrc
                          ? 'bg-[#281E38] text-[#F7F2FC] font-bold ring-1 ring-inset ring-[#C4A4DA]'
                          : 'bg-[#0E0C14] text-[#F7F2FC]'
                    }`}
                  >
                    {ch}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {visibleSteps.length > 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-2">
            {visibleSteps.map((st, idx) => {
              const isSelected = idx === safeStepIdx;
              return (
                <button
                  key={`shift-chip-${idx}`}
                  type="button"
                  aria-pressed={isSelected}
                  onMouseEnter={() => setSelectedStep(idx)}
                  onFocus={() => setSelectedStep(idx)}
                  onClick={() => setSelectedStep(idx)}
                  className={`crypto-focus min-w-[46px] min-h-[58px] px-2.5 py-1.5 rounded-xl border flex flex-col items-center justify-center gap-0.5 transition-all ${
                    isSelected
                      ? 'bg-[#1D1628] border-[#F7F2FC] shadow-[0_0_0_1px_rgba(247,242,252,0.35)]'
                      : 'bg-[#0C0A12] border-[#9E7EB5]/20 hover:border-[#C4A4DA]/45'
                  }`}
                >
                  <span className="font-mono text-xs text-[#ABA0B8]">{st.srcDisplay}</span>
                  <span className="font-mono text-[10.5px] font-bold text-[#F7F2FC]">
                    {st.chipMid}
                  </span>
                  <span className="font-mono text-xs font-bold text-[#C4A4DA]">
                    {st.dstDisplay}
                  </span>
                </button>
              );
            })}
          </div>

          {steps.length > MAX_RENDERED_CHIPS && (
            <button
              type="button"
              onClick={() => setShowAllChips((v) => !v)}
              className="crypto-focus min-h-[44px] px-2 inline-flex items-center font-mono text-xs text-[#C4A4DA] hover:text-[#F7F2FC] underline underline-offset-2"
            >
              {showAllChips
                ? `Ringkas tampilan (${MAX_RENDERED_CHIPS} karakter pertama)`
                : `Tampilkan semua ${steps.length} karakter`}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function RailFenceVisualizer({
  rails,
  offset,
  mode,
  stageInput,
  stageOutput,
}: {
  rails: number;
  offset: number;
  mode: 'encrypt' | 'decrypt';
  stageInput: string;
  stageOutput: string;
}) {
  const [selectedCol, setSelectedCol] = useState<number | null>(null);
  const plainTimeline = mode === 'encrypt' ? stageInput : stageOutput;
  const chars = Array.from(plainTimeline).slice(0, MAX_GRID_COLS);
  const truncated = Array.from(plainTimeline).length > MAX_GRID_COLS;

  const railData = useMemo(() => {
    const safeRails = Math.min(Math.max(2, rails), 16);
    const period = 2 * (safeRails - 1);
    const startOff = mod(Math.max(0, offset), period);
    const colToRail: number[] = [];
    const perRailCols: number[][] = Array.from({ length: safeRails }, () => []);

    chars.forEach((_, idx) => {
      const step = (startOff + idx) % period;
      const r = step < safeRails ? step : period - step;
      colToRail.push(r);
      perRailCols[r].push(idx);
    });

    const readOrderMap = new Map<number, number>();
    let order = 1;
    perRailCols.forEach((rowCols) => {
      rowCols.forEach((cIdx) => {
        readOrderMap.set(cIdx, order);
        order += 1;
      });
    });

    return { safeRails, colToRail, readOrderMap };
  }, [chars, rails, offset]);

  const activeCol =
    selectedCol !== null && selectedCol < chars.length
      ? selectedCol
      : chars.length > 0
        ? 0
        : null;

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">
          {mode === 'encrypt'
            ? 'Karakter disusun mengikuti jalur diagonal zigzag, lalu dibaca horizontal per baris rel.'
            : 'Ciphertext ditempatkan horizontal per baris rel, lalu dibaca kembali mengikuti jalur diagonal zigzag.'}
        </p>
        <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
          {rails} Rail{offset > 0 ? ` · Offset ${offset}` : ''}
        </span>
      </div>

      {chars.length === 0 ? (
        <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
          Grid {rails} Rail siap. Ketik teks pada panel Data Input untuk melihat jalur diagonal zigzag.
        </div>
      ) : (
        <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 space-y-2.5">
          {activeCol !== null && (
            <div className="font-mono text-[11px] text-[#ABA0B8]">
              Posisi Zigzag <strong className="text-[#F7F2FC]">#{activeCol + 1}</strong> (
              <strong className="text-[#C4A4DA]">
                {chars[activeCol] === ' ' ? '␣' : chars[activeCol]}
              </strong>
              ) berada di{' '}
              <strong className="text-[#C4A4DA]">Rail {railData.colToRail[activeCol] + 1}</strong>{' '}
              dan dibaca pada urutan horizontal{' '}
              <strong className="text-[#F7F2FC]">#{railData.readOrderMap.get(activeCol)}</strong>.
            </div>
          )}

          <div data-lenis-prevent className="crypto-scroll overflow-x-auto pb-1">
            <table className="border-collapse font-mono text-xs select-none">
              <tbody>
                {Array.from({ length: railData.safeRails }, (_, rIdx) => (
                  <tr key={`rf-row-${rIdx}`}>
                    <th
                      scope="row"
                      className="sticky left-0 z-10 bg-[#120F18] border border-[#9E7EB5]/20 px-3 py-1.5 text-left text-[11px] font-semibold text-[#ABA0B8] whitespace-nowrap"
                    >
                      Rail {rIdx + 1}
                    </th>
                    {chars.map((ch, cIdx) => {
                      const hit = railData.colToRail[cIdx] === rIdx;
                      const isFocused = hit && activeCol === cIdx;
                      if (!hit) {
                        return (
                          <td
                            key={`rf-c-${rIdx}-${cIdx}`}
                            className="w-[44px] min-w-[44px] h-[44px] text-center border border-[#9E7EB5]/12 bg-[#09080D] text-[#ABA0B8]/30"
                          >
                            ·
                          </td>
                        );
                      }
                      return (
                        <td
                          key={`rf-c-${rIdx}-${cIdx}`}
                          className="p-0 border border-[#C4A4DA]/55"
                        >
                          <button
                            type="button"
                            onMouseEnter={() => setSelectedCol(cIdx)}
                            onFocus={() => setSelectedCol(cIdx)}
                            onClick={() => setSelectedCol(cIdx)}
                            aria-label={`Karakter ${ch} pada Rail ${rIdx + 1} kolom ${cIdx + 1}`}
                            className={`crypto-focus w-[44px] min-w-[44px] h-[44px] flex items-center justify-center font-bold transition-colors ${
                              isFocused
                                ? 'bg-[#6F3896] text-white ring-1 ring-inset ring-[#F7F2FC]'
                                : 'bg-[#4C2365]/45 text-[#F7F2FC] hover:bg-[#5E2C7D]'
                            }`}
                          >
                            {ch === ' ' ? '␣' : ch}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {truncated && (
            <p className="font-mono text-[11px] text-[#ABA0B8]">
              Menampilkan {MAX_GRID_COLS} kolom pertama pada grid agar tetap ringkas dan terbaca.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

interface PlayfairPairTrace {
  inA: string;
  inB: string;
  outA: string;
  outB: string;
  r1: number;
  c1: number;
  r2: number;
  c2: number;
  or1: number;
  oc1: number;
  or2: number;
  oc2: number;
  rule: 'Sebaris' | 'Sekolom' | 'Persegi';
}

function PlayfairVisualizer({
  stageKey,
  options,
  mode,
  stageInput,
}: {
  stageKey: string;
  options: Record<string, string | number>;
  mode: 'encrypt' | 'decrypt';
  stageInput: string;
}) {
  const [selectedPair, setSelectedPair] = useState(0);

  const parsed = useMemo(() => {
    const gridMode = String(options.grid_mode || '5x5').toLowerCase() === '6x6' ? '6x6' : '5x5';
    const size = gridMode === '6x6' ? 6 : 5;
    let repFrom = String(options.replace_from || 'J').trim().toUpperCase().slice(0, 1) || 'J';
    let repTo = String(options.replace_to || 'I').trim().toUpperCase().slice(0, 1) || 'I';

    let basePool: string[];
    if (size === 5) {
      if (!/^[A-Z]$/.test(repFrom) || !/^[A-Z]$/.test(repTo) || repFrom === repTo) {
        repFrom = 'J';
        repTo = 'I';
      }
      basePool = Array.from('ABCDEFGHIJKLMNOPQRSTUVWXYZ').filter((c) => c !== repFrom);
    } else {
      repFrom = '';
      repTo = '';
      basePool = Array.from('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789');
    }

    const allowed = new Set(basePool);
    let rawKw = stageKey.toUpperCase();
    if (size === 5 && repFrom) {
      rawKw = rawKw.split(repFrom).join(repTo);
    }
    const kwChars = Array.from(rawKw).filter((c) => allowed.has(c));
    if (kwChars.length === 0) return null;

    const seen = new Set<string>();
    const ordered: string[] = [];
    for (const ch of [...kwChars, ...basePool]) {
      if (!seen.has(ch)) {
        seen.add(ch);
        ordered.push(ch);
      }
    }

    let filler = String(options.filler_char || 'X').trim().toUpperCase().slice(0, 1) || 'X';
    if (size === 5 && filler === repFrom) filler = repTo;
    if (!allowed.has(filler)) filler = allowed.has('X') ? 'X' : basePool[basePool.length - 1];
    const altFiller =
      filler !== 'Q' && allowed.has('Q')
        ? 'Q'
        : filler !== 'Z' && allowed.has('Z')
          ? 'Z'
          : ordered[0];

    const matrix: string[][] = [];
    const posMap = new Map<string, [number, number]>();
    for (let r = 0; r < size; r += 1) {
      const row = ordered.slice(r * size, (r + 1) * size);
      matrix.push(row);
      row.forEach((ch, c) => posMap.set(ch, [r, c]));
    }

    const extracted: string[] = [];
    for (const ch of Array.from(stageInput)) {
      let up = ch.toUpperCase();
      if (size === 5 && repFrom && up === repFrom) up = repTo;
      if (allowed.has(up)) extracted.push(up);
    }

    const rawPairs: Array<[string, string]> = [];
    if (extracted.length > 0) {
      if (mode === 'decrypt') {
        for (let i = 0; i + 1 < extracted.length; i += 2) {
          rawPairs.push([extracted[i], extracted[i + 1]]);
        }
      } else {
        let idx = 0;
        while (idx < extracted.length) {
          const first = extracted[idx];
          if (idx + 1 < extracted.length) {
            const second = extracted[idx + 1];
            if (first === second) {
              rawPairs.push([first, first === filler ? altFiller : filler]);
              idx += 1;
            } else {
              rawPairs.push([first, second]);
              idx += 2;
            }
          } else {
            rawPairs.push([first, first === filler ? altFiller : filler]);
            idx += 1;
          }
        }
      }
    }

    const shift = mode === 'encrypt' ? 1 : -1;
    const pairTraces: PlayfairPairTrace[] = rawPairs.slice(0, 32).map(([a, b]) => {
      const [r1, c1] = posMap.get(a)!;
      const [r2, c2] = posMap.get(b)!;
      if (r1 === r2) {
        const oc1 = mod(c1 + shift, size);
        const oc2 = mod(c2 + shift, size);
        return {
          inA: a,
          inB: b,
          outA: matrix[r1][oc1],
          outB: matrix[r2][oc2],
          r1,
          c1,
          r2,
          c2,
          or1: r1,
          oc1,
          or2: r2,
          oc2,
          rule: 'Sebaris',
        };
      }
      if (c1 === c2) {
        const or1 = mod(r1 + shift, size);
        const or2 = mod(r2 + shift, size);
        return {
          inA: a,
          inB: b,
          outA: matrix[or1][c1],
          outB: matrix[or2][c2],
          r1,
          c1,
          r2,
          c2,
          or1,
          oc1: c1,
          or2,
          oc2: c2,
          rule: 'Sekolom',
        };
      }
      return {
        inA: a,
        inB: b,
        outA: matrix[r1][c2],
        outB: matrix[r2][c1],
        r1,
        c1,
        r2,
        c2,
        or1: r1,
        oc1: c2,
        or2: r2,
        oc2: c1,
        rule: 'Persegi',
      };
    });

    return { matrix, size, repFrom, repTo, filler, pairTraces };
  }, [stageKey, options, mode, stageInput]);

  if (!parsed) {
    return (
      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
        Isi kata kunci Playfair atau klik Generate Key untuk menyusun matriks digraf.
      </div>
    );
  }

  const activePair =
    parsed.pairTraces.length > 0
      ? parsed.pairTraces[Math.min(selectedPair, parsed.pairTraces.length - 1)]
      : null;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">
          Matriks {parsed.size}x{parsed.size} memetakan pasangan 2 huruf (digraf) dengan aturan sebaris, sekolom, atau sudut persegi panjang.
        </p>
        <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
          Grid {parsed.size}x{parsed.size}
          {parsed.size === 5 ? ` · ${parsed.repFrom}->${parsed.repTo}` : ' · A-Z + 0-9'} · Filler {parsed.filler}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-[auto_minmax(0,1fr)] gap-4 items-start bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3.5">
        <div className="inline-block mx-auto md:mx-0">
          <div
            className="grid gap-1.5 p-2 rounded-xl bg-[#09080D] border border-[#9E7EB5]/20"
            style={{ gridTemplateColumns: `repeat(${parsed.size}, minmax(38px, 38px))` }}
          >
            {parsed.matrix.map((row, rIdx) =>
              row.map((cell, cIdx) => {
                const isIn =
                  activePair &&
                  ((activePair.r1 === rIdx && activePair.c1 === cIdx) ||
                    (activePair.r2 === rIdx && activePair.c2 === cIdx));
                const isOut =
                  activePair &&
                  ((activePair.or1 === rIdx && activePair.oc1 === cIdx) ||
                    (activePair.or2 === rIdx && activePair.oc2 === cIdx));

                return (
                  <div
                    key={`pf-${rIdx}-${cIdx}`}
                    className={`h-[38px] rounded-lg flex items-center justify-center font-mono text-xs font-bold border transition-all ${
                      isOut
                        ? 'bg-[#6F3896] border-[#F7F2FC] text-white'
                        : isIn
                          ? 'bg-[#251B34] border-[#C4A4DA] text-[#F7F2FC]'
                          : 'bg-[#120F18] border-[#9E7EB5]/18 text-[#ABA0B8]'
                    }`}
                  >
                    {cell}
                  </div>
                );
              })
            )}
          </div>
        </div>

        <div className="space-y-2.5 min-w-0">
          {activePair ? (
            <>
              <div className="bg-[#120F18] border border-[#9E7EB5]/20 rounded-lg px-3 py-2 text-xs text-[#F7F2FC] leading-relaxed">
                <span className="font-mono font-semibold text-[#C4A4DA]">
                  Digraf {activePair.inA}
                  {activePair.inB} -&gt; {activePair.outA}
                  {activePair.outB} ({activePair.rule}):
                </span>{' '}
                {activePair.rule === 'Sebaris'
                  ? `Kedua huruf berada di baris ${activePair.r1 + 1}, bergeser ${mode === 'encrypt' ? 'ke kanan (+1)' : 'ke kiri (-1)'}.`
                  : activePair.rule === 'Sekolom'
                    ? `Kedua huruf berada di kolom ${activePair.c1 + 1}, bergeser ${mode === 'encrypt' ? 'ke bawah (+1)' : 'ke atas (-1)'}.`
                    : `Sudut persegi menukar kolom (${activePair.inA} mengambil kolom ${activePair.inB}, ${activePair.inB} mengambil kolom ${activePair.inA}).`}
              </div>

              <div className="flex flex-wrap gap-2">
                {parsed.pairTraces.map((pt, idx) => {
                  const isAct = idx === Math.min(selectedPair, parsed.pairTraces.length - 1);
                  return (
                    <button
                      key={`pf-pair-${idx}`}
                      type="button"
                      aria-pressed={isAct}
                      onMouseEnter={() => setSelectedPair(idx)}
                      onFocus={() => setSelectedPair(idx)}
                      onClick={() => setSelectedPair(idx)}
                      className={`crypto-focus min-h-[46px] px-3 py-1 rounded-xl border text-left transition-all ${
                        isAct
                          ? 'bg-[#1D1628] border-[#F7F2FC]'
                          : 'bg-[#0C0A12] border-[#9E7EB5]/20 hover:border-[#C4A4DA]/45'
                      }`}
                    >
                      <span className="block font-mono text-[10.5px] text-[#ABA0B8]">
                        {pt.inA}
                        {pt.inB} · {pt.rule}
                      </span>
                      <span className="block font-mono text-xs font-bold text-[#C4A4DA]">
                        -&gt; {pt.outA}
                        {pt.outB}
                      </span>
                    </button>
                  );
                })}
              </div>
            </>
          ) : (
            <div className="text-xs text-[#ABA0B8] py-2">
              Matriks kunci aktif. Ketik teks pada panel Data Input untuk melihat pemetaan pasangan digraf di dalam matriks.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function HillVisualizer({
  stageKey,
  options,
  mode,
  stageInput,
}: {
  stageKey: string;
  options: Record<string, string | number>;
  mode: 'encrypt' | 'decrypt';
  stageInput: string;
}) {
  const [selectedVec, setSelectedVec] = useState(0);

  const parsed = useMemo(() => {
    const sub = resolveSubContext({ ...options, case_strategy: 'ignore' });
    if (!sub) return null;
    const { alphaChars, lookup } = sub;
    const mLen = alphaChars.length;
    const stripped = stageKey.trim();
    if (!stripped) return null;

    let mat: number[][] | null = null;
    const parts = stripped.split(/[\s,;]+/).filter(Boolean);
    if ((parts.length === 4 || parts.length === 9) && parts.every((p) => /^[+-]?\d+$/.test(p))) {
      const nums = parts.map((p) => mod(parseInt(p, 10), mLen));
      const sz = nums.length === 4 ? 2 : 3;
      mat = Array.from({ length: sz }, (_, r) => nums.slice(r * sz, (r + 1) * sz));
    } else {
      const cleanChars = Array.from(stripped).filter((c) => !/\s/.test(c));
      if (
        (cleanChars.length === 4 || cleanChars.length === 9) &&
        cleanChars.every((c) => lookup.has(c.toLowerCase()))
      ) {
        const nums = cleanChars.map((c) => lookup.get(c.toLowerCase())!);
        const sz = nums.length === 4 ? 2 : 3;
        mat = Array.from({ length: sz }, (_, r) => nums.slice(r * sz, (r + 1) * sz));
      }
    }
    if (!mat) return null;

    const sz = mat.length;
    let det = 0;
    let adj: number[][] = [];
    if (sz === 2) {
      det = mod(mat[0][0] * mat[1][1] - mat[0][1] * mat[1][0], mLen);
      adj = [
        [mod(mat[1][1], mLen), mod(-mat[0][1], mLen)],
        [mod(-mat[1][0], mLen), mod(mat[0][0], mLen)],
      ];
    } else {
      const [a, b, c] = mat[0];
      const [d, e, f] = mat[1];
      const [g, h, i] = mat[2];
      det = mod(a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g), mLen);
      const cof = [
        [e * i - f * h, -(d * i - f * g), d * h - e * g],
        [-(b * i - c * h), a * i - c * g, -(a * h - b * g)],
        [b * f - c * e, -(a * f - c * d), a * e - b * d],
      ];
      adj = Array.from({ length: 3 }, (_, col) =>
        Array.from({ length: 3 }, (__, r) => mod(cof[r][col], mLen))
      );
    }

    const detInv = gcd(det, mLen) === 1 ? modInverse(det, mLen) : null;
    if (detInv === null) {
      return { invalidDet: det, mLen, mat, sz };
    }

    const invMat = adj.map((row) => row.map((v) => mod(detInv * v, mLen)));
    const activeMat = mode === 'encrypt' ? mat : invMat;

    const rawPad = String(options.pad_char || 'X').trim().toLowerCase().slice(0, 1);
    const padIdx = lookup.get(rawPad) ?? mLen - 1;
    const indices: number[] = [];
    for (const ch of Array.from(stageInput)) {
      const idx = lookup.get(ch.toLowerCase());
      if (idx !== undefined) indices.push(idx);
    }

    const blocks: Array<{
      inVec: number[];
      outVec: number[];
      inStr: string;
      outStr: string;
      equations: string[];
    }> = [];

    if (indices.length > 0 && !(mode === 'decrypt' && indices.length % sz !== 0)) {
      const padded = [...indices];
      while (padded.length % sz !== 0) padded.push(padIdx);
      for (let start = 0; start < Math.min(padded.length, sz * 24); start += sz) {
        const vec = padded.slice(start, start + sz);
        const outVec: number[] = [];
        const equations: string[] = [];
        activeMat.forEach((row) => {
          const sum = row.reduce((acc, val, col) => acc + val * vec[col], 0);
          const res = mod(sum, mLen);
          outVec.push(res);
          const terms = row.map((val, col) => `${val}·${vec[col]}`).join(' + ');
          equations.push(
            `(${terms}) mod ${mLen} = ${res} (${alphaChars[res].toUpperCase()})`
          );
        });
        blocks.push({
          inVec: vec,
          outVec,
          inStr: vec.map((v) => alphaChars[v].toUpperCase()).join(''),
          outStr: outVec.map((v) => alphaChars[v].toUpperCase()).join(''),
          equations,
        });
      }
    }

    return { invalidDet: null, mLen, mat, invMat, activeMat, det, sz, blocks };
  }, [stageKey, options, mode, stageInput]);

  if (!parsed) {
    return (
      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
        Isi 4 angka/huruf (matriks 2x2) atau 9 angka/huruf (matriks 3x3) untuk menampilkan perkalian matriks Hill.
      </div>
    );
  }

  if (parsed.invalidDet !== null) {
    return (
      <div className="bg-[#24101C] border border-[#FDA4AF]/40 rounded-xl p-3 text-xs text-[#FDA4AF]">
        Determinan matriks saat ini ({parsed.invalidDet} mod {parsed.mLen}) tidak koprima dengan {parsed.mLen}. Pilih kunci lain atau klik Generate Key.
      </div>
    );
  }

  const activeBlock =
    parsed.blocks.length > 0
      ? parsed.blocks[Math.min(selectedVec, parsed.blocks.length - 1)]
      : null;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">
          Setiap blok {parsed.sz} karakter diubah menjadi vektor angka lalu dikalikan dengan matriks{' '}
          {mode === 'encrypt' ? 'K' : 'invers K^-1'} modulo {parsed.mLen}.
        </p>
        <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
          Ordo {parsed.sz}x{parsed.sz} · det(K) = {parsed.det} mod {parsed.mLen}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-[auto_minmax(0,1fr)] gap-4 items-start bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3.5">
        <div className="flex flex-wrap items-center gap-3">
          <div className="space-y-1">
            <span className="block font-mono text-[11px] text-[#ABA0B8]">
              {mode === 'encrypt' ? 'Matriks Aktif K' : 'Matriks Kunci K'}
            </span>
            <div
              className="grid gap-1.5 p-2.5 rounded-xl bg-[#09080D] border border-[#9E7EB5]/25"
              style={{ gridTemplateColumns: `repeat(${parsed.sz}, minmax(36px, 36px))` }}
            >
              {parsed.mat.flatMap((row, r) =>
                row.map((val, c) => (
                  <div
                    key={`hm-k-${r}-${c}`}
                    className="h-[34px] rounded-md bg-[#15121C] border border-[#9E7EB5]/20 flex items-center justify-center font-mono text-xs font-bold text-[#F7F2FC]"
                  >
                    {val}
                  </div>
                ))
              )}
            </div>
          </div>

          {mode === 'decrypt' && (
            <div className="space-y-1">
              <span className="block font-mono text-[11px] text-[#C4A4DA]">
                Matriks Dekripsi K^-1
              </span>
              <div
                className="grid gap-1.5 p-2.5 rounded-xl bg-[#151020] border border-[#C4A4DA]/45"
                style={{ gridTemplateColumns: `repeat(${parsed.sz}, minmax(36px, 36px))` }}
              >
                {parsed.invMat.flatMap((row, r) =>
                  row.map((val, c) => (
                    <div
                      key={`hm-inv-${r}-${c}`}
                      className="h-[34px] rounded-md bg-[#241934] border border-[#C4A4DA]/35 flex items-center justify-center font-mono text-xs font-bold text-[#F7F2FC]"
                    >
                      {val}
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>

        <div className="space-y-2.5 min-w-0">
          {activeBlock ? (
            <>
              <div className="bg-[#120F18] border border-[#9E7EB5]/20 rounded-lg p-2.5 space-y-1 font-mono text-xs">
                <div className="text-[#C4A4DA] font-semibold">
                  Vektor [{activeBlock.inStr}] = [{activeBlock.inVec.join(', ')}] -&gt; [
                  {activeBlock.outStr}]
                </div>
                {activeBlock.equations.map((eq, i) => (
                  <div key={`heq-${i}`} className="text-[11.5px] text-[#F7F2FC]">
                    Baris {i + 1}: {eq}
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap gap-2">
                {parsed.blocks.map((blk, idx) => {
                  const isAct = idx === Math.min(selectedVec, parsed.blocks.length - 1);
                  return (
                    <button
                      key={`hill-blk-${idx}`}
                      type="button"
                      aria-pressed={isAct}
                      onMouseEnter={() => setSelectedVec(idx)}
                      onFocus={() => setSelectedVec(idx)}
                      onClick={() => setSelectedVec(idx)}
                      className={`crypto-focus min-h-[44px] px-3 py-1 rounded-xl border font-mono text-xs transition-all ${
                        isAct
                          ? 'bg-[#1D1628] border-[#F7F2FC] text-[#F7F2FC] font-bold'
                          : 'bg-[#0C0A12] border-[#9E7EB5]/20 text-[#ABA0B8] hover:border-[#C4A4DA]/45'
                      }`}
                    >
                      {blk.inStr} -&gt; <span className="text-[#C4A4DA]">{blk.outStr}</span>
                    </button>
                  );
                })}
              </div>
            </>
          ) : (
            <div className="text-xs text-[#ABA0B8] py-2">
              Matriks Hill valid dan memiliki invers. Ketik teks pada panel Data Input untuk melihat perkalian vektor per blok.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function TranspositionVisualizer({
  algorithm,
  stageKey,
  options,
  mode,
  stageInput,
  stageOutput,
}: {
  algorithm: string;
  stageKey: string;
  options: Record<string, string | number>;
  mode: 'encrypt' | 'decrypt';
  stageInput: string;
  stageOutput: string;
}) {
  const [selectedOrder, setSelectedOrder] = useState(0);
  const parsedKey = useMemo(() => parsePermutationKey(stageKey), [stageKey]);

  if (!parsedKey) {
    return (
      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
        Isi urutan angka kolom (misal 3,1,4,2) atau kata kunci minimal 2 karakter untuk melihat tabel transposisi.
      </div>
    );
  }

  const { perm, headers } = parsedKey;
  const numCols = perm.length;
  const padMode = String(options.pad_mode || 'pad').toLowerCase() === 'none' ? 'none' : 'pad';
  const rawPad = String(options.pad_char || 'X');
  const padChar = rawPad[0] || 'X';

  const baseGridText = mode === 'encrypt' ? stageInput : stageOutput;
  let working = baseGridText;
  if (mode === 'encrypt' && padMode === 'pad' && working.length > 0 && working.length % numCols !== 0) {
    working += padChar.repeat(numCols - (working.length % numCols));
  }

  const chars = Array.from(working);
  const rows: string[][] = [];
  for (let i = 0; i < Math.min(chars.length, numCols * 14); i += numCols) {
    rows.push(chars.slice(i, i + numCols));
  }

  const isColumnar = algorithm === 'columnar_transposition';
  const invPerm = new Array<number>(numCols).fill(0);
  perm.forEach((rank, colIdx) => {
    invPerm[rank - 1] = colIdx;
  });

  const safeOrder = Math.min(selectedOrder, numCols - 1);
  const highlightedCol = isColumnar ? invPerm[safeOrder] : (perm[safeOrder] ?? 1) - 1;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">
          {isColumnar
            ? 'Teks disusun per baris ke dalam grid, lalu kolom dibaca vertikal mulai dari peringkat #1.'
            : 'Setiap baris blok menukar posisi karakter sesuai urutan indeks permutasi kolom.'}
        </p>
        <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
          {numCols} Kolom · {padMode === 'pad' ? `Pad '${padChar}'` : 'Tanpa Padding'}
        </span>
      </div>

      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 space-y-2.5">
        <div className="flex flex-wrap gap-1.5">
          {Array.from({ length: numCols }, (_, ordIdx) => {
            const targetCol = isColumnar ? invPerm[ordIdx] : (perm[ordIdx] ?? 1) - 1;
            const isAct = ordIdx === safeOrder;
            return (
              <button
                key={`tr-ord-${ordIdx}`}
                type="button"
                aria-pressed={isAct}
                onMouseEnter={() => setSelectedOrder(ordIdx)}
                onFocus={() => setSelectedOrder(ordIdx)}
                onClick={() => setSelectedOrder(ordIdx)}
                className={`crypto-focus min-h-[44px] px-3 py-1 rounded-lg border font-mono text-[11px] transition-colors ${
                  isAct
                    ? 'bg-[#4C2365] border-[#F7F2FC] text-[#F7F2FC] font-bold'
                    : 'bg-[#09080D] border-[#9E7EB5]/20 text-[#ABA0B8] hover:border-[#C4A4DA]/45'
                }`}
              >
                {isColumnar
                  ? `Baca #${ordIdx + 1} (Kol ${targetCol + 1})`
                  : `Posisi ${ordIdx + 1} <- Kol ${targetCol + 1}`}
              </button>
            );
          })}
        </div>

        <div data-lenis-prevent className="crypto-scroll overflow-x-auto pb-1">
          <table className="border-collapse font-mono text-xs select-none">
            <thead>
              <tr>
                <th className="bg-[#120F18] border border-[#9E7EB5]/20 px-2.5 py-1.5 text-left text-[11px] text-[#ABA0B8]">
                  Baris
                </th>
                {perm.map((rank, cIdx) => {
                  const isHi = cIdx === highlightedCol;
                  return (
                    <th
                      key={`tr-th-${cIdx}`}
                      className={`min-w-[52px] px-2 py-1.5 border text-center transition-colors ${
                        isHi
                          ? 'bg-[#6F3896] border-[#F7F2FC] text-white'
                          : 'bg-[#120F18] border-[#9E7EB5]/20 text-[#C4A4DA]'
                      }`}
                    >
                      <div className="text-xs font-bold">{headers[cIdx]}</div>
                      <div className="text-[10px] opacity-85">
                        {isColumnar ? `#${rank}` : `P:${rank}`}
                      </div>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr>
                  <td
                    colSpan={numCols + 1}
                    className="px-3 py-3 text-xs text-[#ABA0B8] border border-[#9E7EB5]/15 bg-[#09080D]"
                  >
                    Ketik teks pada Data Input untuk mengisi baris grid transposisi.
                  </td>
                </tr>
              ) : (
                rows.map((row, rIdx) => (
                  <tr key={`tr-r-${rIdx}`}>
                    <td className="bg-[#120F18] border border-[#9E7EB5]/20 px-2.5 py-1.5 text-[11px] text-[#ABA0B8]">
                      B{rIdx + 1}
                    </td>
                    {Array.from({ length: numCols }, (_, cIdx) => {
                      const ch = row[cIdx];
                      const isHi = cIdx === highlightedCol;
                      return (
                        <td
                          key={`tr-cell-${rIdx}-${cIdx}`}
                          className={`h-[34px] text-center border font-bold transition-colors ${
                            ch === undefined
                              ? 'bg-[#09080D] border-[#9E7EB5]/12 text-[#ABA0B8]/30'
                              : isHi
                                ? 'bg-[#4C2365]/60 border-[#C4A4DA] text-white'
                                : 'bg-[#0E0C14] border-[#9E7EB5]/18 text-[#F7F2FC]'
                          }`}
                        >
                          {ch === undefined ? '·' : ch === ' ' ? '␣' : ch}
                        </td>
                      );
                    })}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function ModernStreamVisualizer({
  algorithm,
  mode,
  stageKey,
  options,
  stageInput,
  stageOutput,
}: {
  algorithm: string;
  mode: 'encrypt' | 'decrypt';
  stageKey: string;
  options: Record<string, string | number>;
  stageInput: string;
  stageOutput: string;
}) {
  const [selectedByteIdx, setSelectedByteIdx] = useState(0);
  const [selectedSegment, setSelectedSegment] = useState<'nonce' | 'payload' | 'tag'>('nonce');
  const outEnc = String(options.output_encoding || 'base64').toLowerCase();

  if (algorithm === 'xor_stream') {
    const keyBytes = parseXorKeyBytes(stageKey, String(options.key_format || 'auto'));
    if (!keyBytes || keyBytes.length === 0) {
      return (
        <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
          Isi kunci XOR atau klik Generate Key untuk membuka inspektor operasi bit XOR per byte.
        </div>
      );
    }

    const inputBytes =
      mode === 'encrypt'
        ? new TextEncoder().encode(stageInput)
        : decodeEncodedBytes(stageInput, outEnc) || new Uint8Array();
    const previewLen = Math.min(inputBytes.length, 24);
    const safeIdx = previewLen > 0 ? Math.min(selectedByteIdx, previewLen - 1) : -1;
    const inB = safeIdx >= 0 ? inputBytes[safeIdx] : 0;
    const kB = safeIdx >= 0 ? keyBytes[safeIdx % keyBytes.length] : 0;
    const outB = inB ^ kB;

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-[#ABA0B8]">
            Setiap byte data dioperasikan XOR (bit berbeda menghasilkan 1, bit sama menghasilkan 0) dengan byte kunci berulang.
          </p>
          <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
            Panjang Kunci: {keyBytes.length} B · Output {outEnc.toUpperCase()}
          </span>
        </div>

        {previewLen === 0 ? (
          <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
            Kunci XOR siap ({keyBytes.length} byte). Ketik teks pada Data Input untuk melihat operasi biner per byte.
          </div>
        ) : (
          <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3.5 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 font-mono text-xs">
              <div className="bg-[#120F18] border border-[#9E7EB5]/20 rounded-lg p-2.5">
                <div className="text-[11px] text-[#ABA0B8]">Byte Input #{safeIdx + 1}</div>
                <div className="text-sm font-bold text-[#F7F2FC] mt-0.5">
                  0x{toHexByte(inB)} <span className="text-[#C4A4DA]">({toBinByte(inB)})</span>
                </div>
              </div>
              <div className="bg-[#120F18] border border-[#9E7EB5]/20 rounded-lg p-2.5">
                <div className="text-[11px] text-[#ABA0B8]">
                  Byte Kunci #{(safeIdx % keyBytes.length) + 1}
                </div>
                <div className="text-sm font-bold text-[#F7F2FC] mt-0.5">
                  0x{toHexByte(kB)} <span className="text-[#C4A4DA]">({toBinByte(kB)})</span>
                </div>
              </div>
              <div className="bg-[#231834] border border-[#C4A4DA]/45 rounded-lg p-2.5">
                <div className="text-[11px] text-[#C4A4DA]">Hasil XOR (Input ^ Kunci)</div>
                <div className="text-sm font-bold text-white mt-0.5">
                  0x{toHexByte(outB)} <span className="text-[#E9D5FF]">({toBinByte(outB)})</span>
                </div>
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {Array.from({ length: previewLen }, (_, bIdx) => {
                const bIn = inputBytes[bIdx];
                const bOut = bIn ^ keyBytes[bIdx % keyBytes.length];
                const isAct = bIdx === safeIdx;
                return (
                  <button
                    key={`xor-b-${bIdx}`}
                    type="button"
                    aria-pressed={isAct}
                    onMouseEnter={() => setSelectedByteIdx(bIdx)}
                    onFocus={() => setSelectedByteIdx(bIdx)}
                    onClick={() => setSelectedByteIdx(bIdx)}
                    className={`crypto-focus min-h-[44px] px-2.5 py-1 rounded-lg border font-mono text-[11px] transition-all ${
                      isAct
                        ? 'bg-[#1D1628] border-[#F7F2FC] text-[#F7F2FC] font-bold'
                        : 'bg-[#09080D] border-[#9E7EB5]/20 text-[#ABA0B8] hover:border-[#C4A4DA]/45'
                    }`}
                  >
                    #{bIdx + 1}: {toHexByte(bIn)}-&gt;
                    <span className="text-[#C4A4DA]">{toHexByte(bOut)}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>
    );
  }

  if (algorithm === 'aes_gcm' || algorithm === 'chacha20_poly1305') {
    const encodedPacket = mode === 'encrypt' ? stageOutput : stageInput;
    const rawPacket = decodeEncodedBytes(encodedPacket, outEnc);
    const aadStr = String(options.aad || '');
    const algoTitle = algorithm === 'aes_gcm' ? 'AES-256-GCM' : 'ChaCha20-Poly1305';

    if (!rawPacket || rawPacket.length < 28) {
      return (
        <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
          Struktur paket AEAD {algoTitle}: <span className="font-mono text-[#C4A4DA]">[12B Nonce | Ciphertext | 16B Auth Tag]</span>. Isi teks dan kunci 256-bit untuk membedah byte paket secara langsung.
        </div>
      );
    }

    const nonceBytes = rawPacket.slice(0, 12);
    const payloadBytes = rawPacket.slice(12, rawPacket.length - 16);
    const tagBytes = rawPacket.slice(rawPacket.length - 16);

    const fmtHex = (arr: Uint8Array, limit = 16) => {
      const slice = Array.from(arr.slice(0, limit)).map(toHexByte).join(' ');
      return arr.length > limit ? `${slice} ... (${arr.length} B)` : slice || '(0 B)';
    };

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-[#ABA0B8]">
            Anatomi paket terautentikasi {algoTitle} ({rawPacket.length} byte biner dalam {outEnc.toUpperCase()}).
          </p>
          <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
            256-bit Key · {aadStr ? `AAD ${new TextEncoder().encode(aadStr).length} B` : 'Tanpa AAD'}
          </span>
        </div>

        <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3.5 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <button
              type="button"
              aria-pressed={selectedSegment === 'nonce'}
              onClick={() => setSelectedSegment('nonce')}
              className={`crypto-focus min-h-[54px] p-2.5 rounded-xl border text-left transition-all ${
                selectedSegment === 'nonce'
                  ? 'bg-[#251A36] border-[#F7F2FC]'
                  : 'bg-[#120F18] border-[#9E7EB5]/20 hover:border-[#C4A4DA]/45'
              }`}
            >
              <span className="block font-mono text-[10.5px] text-[#C4A4DA]">1. Nonce / IV (12 B)</span>
              <span className="block font-mono text-xs text-[#F7F2FC] truncate mt-0.5">
                {fmtHex(nonceBytes, 6)}
              </span>
            </button>

            <button
              type="button"
              aria-pressed={selectedSegment === 'payload'}
              onClick={() => setSelectedSegment('payload')}
              className={`crypto-focus min-h-[54px] p-2.5 rounded-xl border text-left transition-all ${
                selectedSegment === 'payload'
                  ? 'bg-[#251A36] border-[#F7F2FC]'
                  : 'bg-[#120F18] border-[#9E7EB5]/20 hover:border-[#C4A4DA]/45'
              }`}
            >
              <span className="block font-mono text-[10.5px] text-[#C4A4DA]">
                2. Ciphertext ({payloadBytes.length} B)
              </span>
              <span className="block font-mono text-xs text-[#F7F2FC] truncate mt-0.5">
                {fmtHex(payloadBytes, 6)}
              </span>
            </button>

            <button
              type="button"
              aria-pressed={selectedSegment === 'tag'}
              onClick={() => setSelectedSegment('tag')}
              className={`crypto-focus min-h-[54px] p-2.5 rounded-xl border text-left transition-all ${
                selectedSegment === 'tag'
                  ? 'bg-[#251A36] border-[#F7F2FC]'
                  : 'bg-[#120F18] border-[#9E7EB5]/20 hover:border-[#C4A4DA]/45'
              }`}
            >
              <span className="block font-mono text-[10.5px] text-[#C4A4DA]">
                3. Auth Tag (16 B)
              </span>
              <span className="block font-mono text-xs text-[#F7F2FC] truncate mt-0.5">
                {fmtHex(tagBytes, 6)}
              </span>
            </button>
          </div>

          <div className="bg-[#120F18] border border-[#9E7EB5]/20 rounded-lg p-2.5 space-y-1">
            <div className="text-xs text-[#ABA0B8]">
              {selectedSegment === 'nonce'
                ? 'Nonce acak 96-bit memastikan plaintext dan kunci yang sama selalu menghasilkan ciphertext berbeda di setiap enkripsi.'
                : selectedSegment === 'payload'
                  ? 'Payload terenkripsi berukuran sama persis dengan byte UTF-8 input tanpa ekspansi padding blok.'
                  : 'Tag autentikasi 128-bit memverifikasi integritas data; perubahan 1 bit saja akan menolak dekripsi.'}
            </div>
            <div className="font-mono text-xs text-[#F7F2FC] break-all">
              Hex:{' '}
              {selectedSegment === 'nonce'
                ? fmtHex(nonceBytes, 12)
                : selectedSegment === 'payload'
                  ? fmtHex(payloadBytes, 24)
                  : fmtHex(tagBytes, 16)}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // RSA-OAEP-2048 block structure inspector
  const hashAlgo = String(options.hash_algo || 'sha256').toLowerCase();
  const hLen = hashAlgo === 'sha1' ? 20 : hashAlgo === 'sha512' ? 64 : 32;
  const maxMsg = hashAlgo === 'sha1' ? 214 : hashAlgo === 'sha512' ? 126 : 190;
  const plainStr = mode === 'encrypt' ? stageInput : stageOutput;
  const msgBytes = new TextEncoder().encode(plainStr).length;
  const encodedCipher = mode === 'encrypt' ? stageOutput : stageInput;
  const cipherBytes = decodeEncodedBytes(encodedCipher, outEnc);

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">
          Struktur blok RSA-OAEP 2048-bit (256 byte) dengan fungsi MGF1-{hashAlgo.toUpperCase()}.
        </p>
        <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
          Payload {msgBytes} / {maxMsg} B maks
        </span>
      </div>

      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3.5 space-y-2.5">
        <div className="grid grid-cols-1 sm:grid-cols-[72px_150px_minmax(0,1fr)] gap-2 font-mono text-xs">
          <div className="bg-[#120F18] border border-[#9E7EB5]/20 rounded-lg p-2 text-center">
            <div className="text-[10.5px] text-[#ABA0B8]">0x00</div>
            <div className="font-bold text-[#F7F2FC]">1 B</div>
          </div>
          <div className="bg-[#1D1628] border border-[#C4A4DA]/35 rounded-lg p-2">
            <div className="text-[10.5px] text-[#C4A4DA]">Masked Seed</div>
            <div className="font-bold text-[#F7F2FC]">
              {hLen} B ({hashAlgo.toUpperCase()})
            </div>
          </div>
          <div className="bg-[#231834] border border-[#C4A4DA]/45 rounded-lg p-2">
            <div className="text-[10.5px] text-[#C4A4DA]">Masked Data Block ({255 - hLen} B)</div>
            <div className="font-bold text-[#F7F2FC]">
              lHash ({hLen}B) + Padding PS ({Math.max(0, maxMsg - msgBytes)}B) + 0x01 + Pesan ({msgBytes}B)
            </div>
          </div>
        </div>

        {cipherBytes && cipherBytes.length > 0 && (
          <div className="font-mono text-[11.5px] text-[#ABA0B8] break-all">
            Blok Terenkripsi ({cipherBytes.length} B):{' '}
            <span className="text-[#F7F2FC]">
              {Array.from(cipherBytes.slice(0, 16)).map(toHexByte).join(' ')} ...
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

function parseReversedTableSet(raw: string | number | undefined): Set<number> {
  if (raw === undefined || raw === null || String(raw).trim() === '') return new Set();
  const out = new Set<number>();
  String(raw)
    .split(/[\s,;]+/)
    .map((s) => s.trim())
    .filter(Boolean)
    .forEach((tok) => {
      if (/^\d+$/.test(tok)) {
        const n = parseInt(tok, 10);
        if (n >= 1) out.add(n);
      }
    });
  return out;
}

function PolyalphabeticChainedVisualizer({
  stageKey,
  options,
  mode,
  stageInput,
  onUpdateOption,
}: {
  stageKey: string;
  options: Record<string, string | number>;
  mode: 'encrypt' | 'decrypt';
  stageInput: string;
  onUpdateOption?: (optName: string, optValue: string | number) => void;
}) {
  const [selectedPos, setSelectedPos] = useState(0);

  const reversedSet = useMemo(
    () => parseReversedTableSet(options.reverse_tables),
    [options.reverse_tables]
  );

  const toggleTableReverse = (kNum: number) => {
    if (!onUpdateOption) return;
    const next = new Set(reversedSet);
    if (next.has(kNum)) {
      next.delete(kNum);
    } else {
      next.add(kNum);
    }
    const sortedCsv = Array.from(next)
      .sort((a, b) => a - b)
      .join(',');
    onUpdateOption('reverse_tables', sortedCsv);
  };

  const parsed = useMemo(() => {
    const sub = resolveSubContext(options);
    if (!sub) return { errorHint: 'Alphabet minimal harus memiliki 2 simbol unik.' };
    const { alphaChars, lookup, caseStrategy, foreignChars } = sub;
    const mLen = alphaChars.length;
    const displayAlpha = alphaChars.map((c) => formatCellSymbol(c, caseStrategy));

    const rawRows = stageKey
      .trim()
      .split(/[\r\n,]+/)
      .map((s) => s.trim())
      .filter(Boolean);

    if (rawRows.length === 0) {
      return {
        waitingHint:
          'Isi minimal 1 baris kata kunci (misal baris 1 = K1, baris 2 = K2, baris 3 = K3) untuk menampilkan tabel berantai.',
      };
    }

    const tablesMeta: Array<{
      kNum: number;
      uniqueKeyword: string;
      kwPrefixLen: number;
      hadDuplicates: boolean;
      cipherDisplayRow: string[];
      fwdMap: number[];
      invMap: number[];
    }> = [];

    for (let rIdx = 0; rIdx < rawRows.length; rIdx += 1) {
      const rowText = rawRows[rIdx];
      const seen = new Set<string>();
      const kwChars: string[] = [];
      let totalInAlpha = 0;

      for (const ch of Array.from(rowText)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        if (lookup.has(probe)) {
          totalInAlpha += 1;
          if (!seen.has(probe)) {
            seen.add(probe);
            kwChars.push(probe);
          }
        } else if (!/\s/.test(ch)) {
          return {
            errorHint: `Karakter '${ch}' pada K${rIdx + 1} tidak ditemukan di Alphabet aktif.`,
          };
        }
      }
      if (kwChars.length === 0) continue;

      const fullRow = [...kwChars, ...alphaChars.filter((c) => !seen.has(c))];
      const fwdMap = fullRow.map((c) => lookup.get(c)!);
      const invMap = new Array<number>(mLen).fill(0);
      fwdMap.forEach((dstIdx, srcCol) => {
        invMap[dstIdx] = srcCol;
      });

      tablesMeta.push({
        kNum: tablesMeta.length + 1,
        uniqueKeyword: kwChars.map((c) => formatCellSymbol(c, caseStrategy)).join(''),
        kwPrefixLen: kwChars.length,
        hadDuplicates: totalInAlpha > kwChars.length,
        cipherDisplayRow: fullRow.map((c) => formatCellSymbol(c, caseStrategy)),
        fwdMap,
        invMap,
      });
    }

    if (tablesMeta.length === 0) {
      return { waitingHint: 'Isi kata kunci Polyalphabetic yang memuat huruf Alphabet aktif.' };
    }

    const execOrder =
      mode === 'encrypt'
        ? tablesMeta.map((_, i) => i)
        : tablesMeta.map((_, i) => i).reverse();

    let currentText = stageInput;
    const stepsData: Array<{
      tIdx: number;
      kNum: number;
      uniqueKeyword: string;
      kwPrefixLen: number;
      hadDuplicates: boolean;
      cipherDisplayRow: string[];
      isReversedConfig: boolean;
      arrowUp: boolean;
      fromLabel: string;
      toLabel: string;
      stepInputText: string;
      stepOutputText: string;
      charMappings: Array<{ colIndex: number; srcSym: string; dstSym: string }>;
    }> = [];

    execOrder.forEach((tIdx, execStepIdx) => {
      const meta = tablesMeta[tIdx];
      const isRev = reversedSet.has(meta.kNum);
      const arrowUp = mode === 'encrypt' ? isRev : !isRev;
      const activeMap = arrowUp ? meta.invMap : meta.fwdMap;

      const outChars: string[] = [];
      const charMappings: Array<{ colIndex: number; srcSym: string; dstSym: string }> = [];

      for (const ch of Array.from(currentText)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        const idx = lookup.get(probe);
        if (idx === undefined) {
          if (foreignChars !== 'ignore') {
            outChars.push(ch);
          }
          continue;
        }
        const outIdx = activeMap[idx];
        const colIndex = arrowUp ? outIdx : idx;
        const casedOut =
          caseStrategy === 'maintain' && /^[a-zA-Z]$/.test(alphaChars[outIdx])
            ? ch >= 'A' && ch <= 'Z'
              ? alphaChars[outIdx].toUpperCase()
              : alphaChars[outIdx].toLowerCase()
            : alphaChars[outIdx];
        outChars.push(casedOut);
        charMappings.push({
          colIndex,
          srcSym: formatCellSymbol(ch, caseStrategy),
          dstSym: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
        });
      }

      const nextText = outChars.join('');
      const prevKNum = execStepIdx > 0 ? tablesMeta[execOrder[execStepIdx - 1]].kNum : 0;

      stepsData.push({
        tIdx,
        kNum: meta.kNum,
        uniqueKeyword: meta.uniqueKeyword,
        kwPrefixLen: meta.kwPrefixLen,
        hadDuplicates: meta.hadDuplicates,
        cipherDisplayRow: meta.cipherDisplayRow,
        isReversedConfig: isRev,
        arrowUp,
        fromLabel:
          execStepIdx === 0
            ? mode === 'encrypt'
              ? 'Plaintext Awal'
              : 'Ciphertext Awal'
            : `Lanjut dari K${prevKNum}`,
        toLabel: `Hasil K${meta.kNum}`,
        stepInputText: currentText,
        stepOutputText: nextText,
        charMappings,
      });

      currentText = nextText;
    });

    const maxChars = stepsData[0]?.charMappings.length || 0;
    return {
      kind: 'ok' as const,
      displayAlpha,
      stepsData,
      maxChars,
    };
  }, [stageKey, options, mode, stageInput, reversedSet]);

  if ('waitingHint' in parsed && parsed.waitingHint) {
    return (
      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
        {parsed.waitingHint}
      </div>
    );
  }

  if ('errorHint' in parsed && parsed.errorHint) {
    return (
      <div className="bg-[#24101C] border border-[#FDA4AF]/40 rounded-xl p-3 text-xs text-[#FDA4AF]">
        {parsed.errorHint}
      </div>
    );
  }

  if (!('kind' in parsed)) return null;

  const { displayAlpha, stepsData, maxChars } = parsed;
  const safePos = maxChars > 0 ? Math.min(selectedPos, maxChars - 1) : -1;
  const totalWidth = LABEL_W + displayAlpha.length * CELL_W;

  const chainSummary =
    safePos >= 0
      ? [
          stepsData[0]?.charMappings[safePos]?.srcSym || '',
          ...stepsData.map(
            (st) =>
              `[K${st.kNum}${st.isReversedConfig ? ' Rev' : ''}] -> ${st.charMappings[safePos]?.dstSym || ''}`
          ),
        ].join(' ')
      : '';

  return (
    <div className="space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">
          {mode === 'encrypt'
            ? 'Enkripsi berantai: output dari K1 diteruskan langsung ke K2, lalu ke K3, dan seterusnya.'
            : 'Dekripsi berantai otomatis membalik urutan dari tabel K terakhir kembali ke K1.'}
        </p>
        <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
          {stepsData.length} Tabel Berantai ({stepsData.map((s) => `K${s.kNum}`).join(' -> ')})
        </span>
      </div>

      {maxChars > 0 && (
        <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 flex flex-wrap items-center justify-between gap-2.5">
          <div className="space-y-0.5 min-w-0">
            <div className="font-mono text-[11px] text-[#ABA0B8]">
              Sorot Jejak Huruf ke-
              <strong className="text-[#F7F2FC]">{safePos + 1}</strong> dari {maxChars} pada seluruh tabel K:
            </div>
            <div className="font-mono text-xs font-semibold text-[#C4A4DA] break-words">
              {chainSummary}
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              disabled={safePos <= 0}
              onClick={() => setSelectedPos((p) => Math.max(0, p - 1))}
              aria-label="Sorot huruf sebelumnya"
              className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#15121C] border border-[#9E7EB5]/25 font-mono text-xs font-semibold text-[#F7F2FC] hover:border-[#C4A4DA]/50 disabled:opacity-40"
            >
              &lt; Huruf
            </button>
            <button
              type="button"
              disabled={safePos >= maxChars - 1}
              onClick={() => setSelectedPos((p) => Math.min(maxChars - 1, p + 1))}
              aria-label="Sorot huruf berikutnya"
              className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#15121C] border border-[#9E7EB5]/25 font-mono text-xs font-semibold text-[#F7F2FC] hover:border-[#C4A4DA]/50 disabled:opacity-40"
            >
              Huruf &gt;
            </button>
          </div>
        </div>
      )}

      <div className="space-y-3">
        {stepsData.map((step, sIdx) => {
          const activeMapItem = safePos >= 0 ? step.charMappings[safePos] || null : null;
          const colCenterX = activeMapItem
            ? LABEL_W + activeMapItem.colIndex * CELL_W + CELL_W / 2
            : 0;

          return (
            <div
              key={`poly-k-${step.kNum}`}
              className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3.5 space-y-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="px-2.5 py-1 rounded-md bg-[#4C2365] border border-[#C4A4DA]/45 font-mono text-xs font-bold text-[#F7F2FC]">
                    K{step.kNum}
                  </span>
                  <span className="font-mono text-xs text-[#F7F2FC]">
                    Kunci: <strong className="text-[#C4A4DA]">{step.uniqueKeyword}</strong>
                    {step.hadDuplicates && (
                      <span className="text-[#ABA0B8]"> (huruf kembar disaring)</span>
                    )}
                  </span>
                  <span
                    className={`font-mono text-[11px] px-2 py-0.5 rounded-md border ${
                      step.arrowUp
                        ? 'bg-[#2A173B] border-[#C4A4DA]/55 text-[#E9D5FF]'
                        : 'bg-[#120F18] border-[#9E7EB5]/25 text-[#ABA0B8]'
                    }`}
                  >
                    {step.arrowUp ? 'Arah: Bawah -> Atas' : 'Arah: Atas -> Bawah'}
                  </span>
                </div>

                <button
                  type="button"
                  aria-pressed={step.isReversedConfig}
                  disabled={!onUpdateOption}
                  onClick={() => toggleTableReverse(step.kNum)}
                  className={`crypto-focus crypto-btn min-h-[44px] px-3.5 rounded-lg border font-mono text-xs font-semibold transition-colors ${
                    step.isReversedConfig
                      ? 'bg-[#6F3896] border-[#F7F2FC] text-white'
                      : 'bg-[#15121C] border-[#9E7EB5]/25 text-[#C4A4DA] hover:border-[#C4A4DA]/60 hover:text-[#F7F2FC]'
                  }`}
                >
                  {step.isReversedConfig ? `Reverse K${step.kNum}: ON` : `Reverse K${step.kNum}`}
                </button>
              </div>

              {stageInput.length > 0 && (
                <div className="bg-[#120F18] border border-[#9E7EB5]/18 rounded-lg px-3 py-2 font-mono text-xs flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-[#ABA0B8]">{step.fromLabel}:</span>
                  <span className="text-[#F7F2FC] font-semibold break-all">
                    {step.stepInputText}
                  </span>
                  <span className="text-[#ABA0B8]">-&gt;</span>
                  <span className="text-[#ABA0B8]">
                    {step.toLabel}
                    {sIdx === stepsData.length - 1 ? ' (Final)' : ''}:
                  </span>
                  <span className="text-[#C4A4DA] font-bold break-all">
                    {step.stepOutputText}
                  </span>
                </div>
              )}

              <div data-lenis-prevent className="crypto-scroll overflow-x-auto pb-1">
                <div
                  className="relative select-none"
                  style={{ width: `${totalWidth}px`, minHeight: `${ROW_H * 2}px` }}
                >
                  <div className="flex border border-[#9E7EB5]/20 rounded-t-lg overflow-hidden">
                    <div
                      className="shrink-0 flex items-center justify-center bg-[#120F18] border-r border-[#9E7EB5]/20 font-mono text-[11px] font-semibold text-[#ABA0B8]"
                      style={{ width: `${LABEL_W}px`, height: `${ROW_H}px` }}
                    >
                      A-Z
                    </div>
                    {displayAlpha.map((ch, cIdx) => {
                      const isCol = activeMapItem?.colIndex === cIdx;
                      const isTarget = isCol && step.arrowUp;
                      const isSource = isCol && !step.arrowUp;
                      return (
                        <div
                          key={`pk-top-${step.kNum}-${cIdx}`}
                          style={{ width: `${CELL_W}px`, height: `${ROW_H}px` }}
                          className={`shrink-0 flex items-center justify-center font-mono text-xs border-r last:border-r-0 border-[#9E7EB5]/15 transition-colors ${
                            isTarget
                              ? 'bg-[#6F3896] text-white font-bold ring-1 ring-inset ring-[#E9D5FF]'
                              : isSource
                                ? 'bg-[#261C35] text-[#F7F2FC] font-bold ring-1 ring-inset ring-[#C4A4DA]'
                                : 'bg-[#0E0C14] text-[#F7F2FC]'
                          }`}
                        >
                          {ch}
                        </div>
                      );
                    })}
                  </div>

                  <div className="flex border-x border-b border-[#9E7EB5]/20 rounded-b-lg overflow-hidden">
                    <div
                      className="shrink-0 flex items-center justify-center bg-[#120F18] border-r border-[#9E7EB5]/20 font-mono text-[11px] font-bold text-[#C4A4DA]"
                      style={{ width: `${LABEL_W}px`, height: `${ROW_H}px` }}
                    >
                      K{step.kNum}
                    </div>
                    {step.cipherDisplayRow.map((ch, cIdx) => {
                      const isCol = activeMapItem?.colIndex === cIdx;
                      const isTarget = isCol && !step.arrowUp;
                      const isSource = isCol && step.arrowUp;
                      const isKwPrefix = cIdx < step.kwPrefixLen;
                      return (
                        <div
                          key={`pk-bot-${step.kNum}-${cIdx}`}
                          style={{ width: `${CELL_W}px`, height: `${ROW_H}px` }}
                          className={`shrink-0 flex items-center justify-center font-mono text-xs border-r last:border-r-0 border-[#9E7EB5]/15 transition-colors ${
                            isTarget
                              ? 'bg-[#6F3896] text-white font-bold ring-1 ring-inset ring-[#E9D5FF]'
                              : isSource
                                ? 'bg-[#261C35] text-[#F7F2FC] font-bold ring-1 ring-inset ring-[#C4A4DA]'
                                : isKwPrefix
                                  ? 'bg-[#0C0A13] text-[#D8B9F0] font-semibold'
                                  : 'bg-[#09080D] text-[#ABA0B8]'
                          }`}
                        >
                          {ch}
                        </div>
                      );
                    })}
                  </div>

                  {activeMapItem && (
                    <svg
                      width={totalWidth}
                      height={ROW_H * 2}
                      viewBox={`0 0 ${totalWidth} ${ROW_H * 2}`}
                      aria-hidden="true"
                      className="pointer-events-none absolute inset-0 z-10"
                    >
                      {!step.arrowUp ? (
                        <g>
                          <path
                            d={`M ${colCenterX + 7} ${ROW_H * 0.52} Q ${colCenterX + 16} ${ROW_H} ${colCenterX + 8} ${ROW_H * 1.46}`}
                            fill="none"
                            stroke="#F7F2FC"
                            strokeWidth="2.2"
                            strokeLinecap="round"
                          />
                          <polygon
                            points={`${colCenterX + 6},${ROW_H * 1.56} ${colCenterX + 13},${ROW_H * 1.38} ${colCenterX + 4},${ROW_H * 1.38}`}
                            fill="#F7F2FC"
                          />
                        </g>
                      ) : (
                        <g>
                          <path
                            d={`M ${colCenterX + 7} ${ROW_H * 1.48} Q ${colCenterX + 16} ${ROW_H} ${colCenterX + 8} ${ROW_H * 0.54}`}
                            fill="none"
                            stroke="#F7F2FC"
                            strokeWidth="2.2"
                            strokeLinecap="round"
                          />
                          <polygon
                            points={`${colCenterX + 6},${ROW_H * 0.44} ${colCenterX + 13},${ROW_H * 0.62} ${colCenterX + 4},${ROW_H * 0.62}`}
                            fill="#F7F2FC"
                          />
                        </g>
                      )}
                    </svg>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function BlockTranspositionExcelVisualizer({
  stageKey,
  options,
  mode,
  stageInput,
  stageOutput,
}: {
  stageKey: string;
  options: Record<string, string | number>;
  mode: 'encrypt' | 'decrypt';
  stageInput: string;
  stageOutput: string;
}) {
  const [selectedBlockNum, setSelectedBlockNum] = useState<number>(1);
  const [selectedGroupIdx, setSelectedGroupIdx] = useState<number>(0);
  const parsedKey = useMemo(() => parsePermutationKey(stageKey), [stageKey]);

  if (!parsedKey) {
    return (
      <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
        Isi urutan blok angka (misal 52143 atau 2,5,4,3,1,7,6) atau kata kunci minimal 2 karakter untuk melihat pembagian blok B1..BN.
      </div>
    );
  }

  const { perm } = parsedKey;
  const numBlocks = perm.length;
  const padMode = String(options.pad_mode || 'pad').toLowerCase() === 'none' ? 'none' : 'pad';
  const rawPad = String(options.pad_char || 'X');
  const padChar = rawPad[0] || 'X';
  const customBlockSize = Math.max(0, Number(options.block_size) || 0);

  const plainRef = mode === 'encrypt' ? stageInput : stageOutput;
  const plainLen = plainRef.length;

  let groups: Array<{
    origBlocks: string[];
    permutedBlocks: Array<{ blockNum: number; content: string }>;
    blockSizeLabel: string;
    paddedCount: number;
  }> = [];

  if (plainLen > 0) {
    if (padMode === 'none') {
      const baseLen = Math.floor(plainLen / numBlocks);
      const rem = plainLen % numBlocks;
      const origBlocks: string[] = [];
      let off = 0;
      for (let i = 0; i < numBlocks; i += 1) {
        const bLen = baseLen + (i < rem ? 1 : 0);
        origBlocks.push(plainRef.slice(off, off + bLen));
        off += bLen;
      }
      groups = [
        {
          origBlocks,
          permutedBlocks: perm.map((bNum) => ({
            blockNum: bNum,
            content: origBlocks[bNum - 1] || '',
          })),
          blockSizeLabel:
            rem === 0 ? `${baseLen} huruf/blok` : `${baseLen}-${baseLen + 1} huruf/blok`,
          paddedCount: 0,
        },
      ];
    } else if (customBlockSize > 0) {
      const groupCap = numBlocks * customBlockSize;
      let working = plainRef;
      let paddedCount = 0;
      if (mode === 'encrypt' && working.length % groupCap !== 0) {
        paddedCount = groupCap - (working.length % groupCap);
        working += padChar.repeat(paddedCount);
      }
      for (let g = 0; g < working.length; g += groupCap) {
        const slice = working.slice(g, g + groupCap);
        if (slice.length < groupCap) break;
        const origBlocks = Array.from({ length: numBlocks }, (_, i) =>
          slice.slice(i * customBlockSize, (i + 1) * customBlockSize)
        );
        groups.push({
          origBlocks,
          permutedBlocks: perm.map((bNum) => ({
            blockNum: bNum,
            content: origBlocks[bNum - 1] || '',
          })),
          blockSizeLabel: `${customBlockSize} huruf/blok`,
          paddedCount: g + groupCap >= working.length ? paddedCount : 0,
        });
      }
    } else {
      const bSize = Math.max(1, Math.ceil(plainLen / numBlocks));
      const targetLen = numBlocks * bSize;
      const paddedCount = mode === 'encrypt' ? Math.max(0, targetLen - plainLen) : 0;
      const working =
        mode === 'encrypt' ? plainRef + padChar.repeat(paddedCount) : plainRef;
      const origBlocks = Array.from({ length: numBlocks }, (_, i) =>
        working.slice(i * bSize, (i + 1) * bSize)
      );
      groups = [
        {
          origBlocks,
          permutedBlocks: perm.map((bNum) => ({
            blockNum: bNum,
            content: origBlocks[bNum - 1] || '',
          })),
          blockSizeLabel: `${bSize} huruf/blok`,
          paddedCount,
        },
      ];
    }
  }

  const activeBlockNum =
    selectedBlockNum >= 1 && selectedBlockNum <= numBlocks ? selectedBlockNum : perm[0] || 1;
  const safeGroupIdx = groups.length > 0 ? Math.min(selectedGroupIdx, groups.length - 1) : 0;
  const currentGroup = groups[safeGroupIdx] || null;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#ABA0B8]">
          {mode === 'encrypt'
            ? `Teks dibagi berurutan menjadi ${numBlocks} blok (B1..B${numBlocks}), lalu urutan blok disusun ulang menjadi ${perm.map((p) => `B${p}`).join(' -> ')}.`
            : `Ciphertext dipecah menurut urutan kunci (${perm.map((p) => `B${p}`).join(' -> ')}), lalu dikembalikan berurutan menjadi B1..B${numBlocks}.`}
        </p>
        <span className="font-mono text-[11px] px-2.5 py-1 rounded-md bg-[#09080D] border border-[#9E7EB5]/25 text-[#C4A4DA]">
          {numBlocks} Blok · {currentGroup ? currentGroup.blockSizeLabel : padMode === 'pad' ? `Pad '${padChar}'` : 'Tanpa Padding'}
        </span>
      </div>

      {!currentGroup ? (
        <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
          Urutan kunci {perm.map((p) => `B${p}`).join(' - ')} siap. Ketik teks pada Data Input untuk melihat pembagian blok B1..B{numBlocks}.
        </div>
      ) : (
        <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3.5 space-y-3.5">
          {groups.length > 1 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {groups.map((_, gIdx) => (
                <button
                  key={`bt-grp-${gIdx}`}
                  type="button"
                  onClick={() => setSelectedGroupIdx(gIdx)}
                  className={`crypto-focus min-h-[44px] px-3 rounded-lg border font-mono text-xs ${
                    gIdx === safeGroupIdx
                      ? 'bg-[#4C2365] border-[#F7F2FC] text-white font-bold'
                      : 'bg-[#120F18] border-[#9E7EB5]/20 text-[#ABA0B8]'
                  }`}
                >
                   Putaran Blok #{gIdx + 1}
                </button>
              ))}
            </div>
          )}

          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#ABA0B8]">
              <span>
                {mode === 'encrypt'
                  ? `1. Pembagian Blok Asli (B1 sampai B${numBlocks})`
                  : `2. Urutan Blok Asli Dipulihkan (B1 sampai B${numBlocks})`}
              </span>
              {currentGroup.paddedCount > 0 && (
                <span className="text-[#C4A4DA]">
                  +{currentGroup.paddedCount} karakter padding &apos;{padChar}&apos; di blok akhir
                </span>
              )}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2">
              {currentGroup.origBlocks.map((blkText, bIdx) => {
                const bNum = bIdx + 1;
                const isSelected = bNum === activeBlockNum;
                return (
                  <button
                    key={`bt-orig-${bNum}`}
                    type="button"
                    aria-pressed={isSelected}
                    onMouseEnter={() => setSelectedBlockNum(bNum)}
                    onFocus={() => setSelectedBlockNum(bNum)}
                    onClick={() => setSelectedBlockNum(bNum)}
                    className={`crypto-focus min-h-[64px] px-3 py-2 rounded-xl border flex flex-col items-center justify-center gap-1 transition-all ${
                      isSelected
                        ? 'bg-[#281B3B] border-[#F7F2FC] shadow-[0_0_0_1px_rgba(247,242,252,0.3)]'
                        : 'bg-[#120F18] border-[#9E7EB5]/22 hover:border-[#C4A4DA]/50'
                    }`}
                  >
                    <span className="font-mono text-sm font-bold tracking-wider text-[#F7F2FC] break-all">
                      {blkText ? blkText.replace(/ /g, '␣') : '(kosong)'}
                    </span>
                    <span
                      className={`font-mono text-[11px] font-bold px-2 py-0.5 rounded ${
                        isSelected
                          ? 'bg-[#6F3896] text-white'
                          : 'bg-[#09080D] text-[#C4A4DA]'
                      }`}
                    >
                      B{bNum}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-1.5 pt-2 border-t border-[#9E7EB5]/18">
            <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px]">
              <span className="text-[#ABA0B8]">
                {mode === 'encrypt'
                  ? '2. Susunan Ulang Blok Mengikuti Kunci'
                  : '1. Urutan Blok pada Ciphertext (Sesuai Kunci)'}
              </span>
              <span className="text-[#C4A4DA] font-semibold">
                Kunci: {perm.join(' - ')} ({perm.map((p) => `B${p}`).join(' ')})
              </span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2">
              {currentGroup.permutedBlocks.map((item, posIdx) => {
                const isSelected = item.blockNum === activeBlockNum;
                return (
                  <button
                    key={`bt-perm-${posIdx}-${item.blockNum}`}
                    type="button"
                    aria-pressed={isSelected}
                    onMouseEnter={() => setSelectedBlockNum(item.blockNum)}
                    onFocus={() => setSelectedBlockNum(item.blockNum)}
                    onClick={() => setSelectedBlockNum(item.blockNum)}
                    className={`crypto-focus min-h-[64px] px-3 py-2 rounded-xl border flex flex-col items-center justify-center gap-1 transition-all ${
                      isSelected
                        ? 'bg-[#6F3896] border-[#F7F2FC] text-white'
                        : 'bg-[#151120] border-[#C4A4DA]/28 hover:border-[#C4A4DA]/60'
                    }`}
                  >
                    <span className="font-mono text-[10.5px] text-[#E9D5FF]">
                      Urutan #{posIdx + 1} · Ambil B{item.blockNum}
                    </span>
                    <span className="font-mono text-sm font-bold tracking-wider text-white break-all">
                      {item.content ? item.content.replace(/ /g, '␣') : '(kosong)'}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="bg-[#120F18] border border-[#9E7EB5]/22 rounded-xl px-3.5 py-2.5 font-mono text-xs flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="text-[#ABA0B8]">
              {mode === 'encrypt' ? `Hasil Gabungan (${perm.join('')}):` : 'Hasil Susun Balik (B1..BN):'}
            </span>
            <span className="break-all font-bold">
              {(mode === 'encrypt'
                ? currentGroup.permutedBlocks
                : currentGroup.origBlocks.map((c, idx) => ({ blockNum: idx + 1, content: c }))
              ).map((seg, sIdx) => {
                const isHi = seg.blockNum === activeBlockNum;
                return (
                  <span
                    key={`bt-out-seg-${sIdx}`}
                    className={
                      isHi
                        ? 'px-1 py-0.5 rounded bg-[#6F3896] text-white ring-1 ring-[#F7F2FC]'
                        : 'text-[#C4A4DA]'
                    }
                  >
                    {seg.content}
                  </span>
                );
              })}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
export function CryptoVisualizer({
  algorithm,
  algoLabel,
  mode,
  stageKey,
  options,
  stageInput,
  stageOutput,
  hasTrace,
  onUpdateOption,
}: VisualizerProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [copiedStageOut, setCopiedStageOut] = useState(false);

  const computedClassic = useMemo(() => {
    const subAlgorithms = new Set([
      'caesar',
      'rot13',
      'atbash',
      'affine',
      'vigenere',
      'beaufort',
      'autokey',
      'gronsfeld',
    ]);
    if (!subAlgorithms.has(algorithm)) return null;

    let effOpts = { ...options };
    const rotVariant = String(options.variant || 'rot13').toLowerCase();
    const customAlphaOverride =
      options.alphabet !== undefined && String(options.alphabet) !== DEFAULT_ALPHA;

    if (algorithm === 'rot13' && !customAlphaOverride) {
      if (rotVariant === 'rot5') {
        effOpts = { ...effOpts, alphabet: '0123456789' };
      } else if (rotVariant === 'rot47') {
        effOpts = {
          ...effOpts,
          alphabet: Array.from({ length: 94 }, (_, i) => String.fromCharCode(33 + i)).join(''),
          case_strategy: 'strict',
        };
      } else if (rotVariant === 'rot18') {
        effOpts = { ...effOpts, alphabet: 'abcdefghijklmnopqrstuvwxyz0123456789' };
      }
    }

    const sub = resolveSubContext(effOpts);
    if (!sub) return { errorHint: 'Alphabet minimal harus memiliki 2 simbol unik.' };
    const { alphaChars, lookup, caseStrategy } = sub;
    const mLen = alphaChars.length;
    const displayAlpha = alphaChars.map((c) => formatCellSymbol(c, caseStrategy));

    if (algorithm === 'atbash') {
      const cipherRow = [...displayAlpha].reverse();
      const steps: TableStep[] = [];
      let pos = 0;
      for (const ch of Array.from(stageInput)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        const idx = lookup.get(probe);
        if (idx === undefined) continue;
        const outIdx = mLen - 1 - idx;
        const colIndex = mode === 'encrypt' ? idx : outIdx;
        steps.push({
          pos,
          srcDisplay: formatCellSymbol(ch, caseStrategy),
          dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
          colIndex,
          tableIndex: 0,
          detailLabel: mode === 'encrypt' ? 'Atas->Bawah' : 'Bawah->Atas',
        });
        pos += 1;
      }
      return {
        kind: 'table' as const,
        displayAlpha,
        cipherTables: [cipherRow],
        steps,
        subtitle: 'Substitusi cermin menukar karakter dari ujung awal dengan ujung akhir alfabet.',
        badgeText: `Cermin M=${mLen}`,
      };
    }

    if (algorithm === 'affine') {
      const parts = stageKey.trim().split(/[\s,;]+/).filter(Boolean);
      if (parts.length !== 2 || !parts.every((p) => /^[+-]?\d+$/.test(p))) {
        return { waitingHint: 'Isi pasangan kunci a,b (misal klik Generate Key) untuk menampilkan tabel Affine.' };
      }
      const aVal = mod(parseInt(parts[0], 10), mLen);
      const bVal = mod(parseInt(parts[1], 10), mLen);
      const aInv = gcd(aVal, mLen) === 1 ? modInverse(aVal, mLen) : null;
      if (aInv === null) {
        return { errorHint: `Nilai a=${aVal} tidak koprima dengan panjang Alphabet (${mLen}).` };
      }
      const cipherIndices = alphaChars.map((_, x) => mod(aVal * x + bVal, mLen));
      const cipherRow = cipherIndices.map((idx) => displayAlpha[idx]);
      const steps: TableStep[] = [];
      let pos = 0;
      for (const ch of Array.from(stageInput)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        const idx = lookup.get(probe);
        if (idx === undefined) continue;
        if (mode === 'encrypt') {
          const outIdx = cipherIndices[idx];
          steps.push({
            pos,
            srcDisplay: formatCellSymbol(ch, caseStrategy),
            dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
            colIndex: idx,
            tableIndex: 0,
            detailLabel: 'Atas->Bawah',
          });
        } else {
          const plainIdx = mod(aInv * (idx - bVal), mLen);
          steps.push({
            pos,
            srcDisplay: formatCellSymbol(ch, caseStrategy),
            dstDisplay: applyDisplayCase(ch, alphaChars[plainIdx], caseStrategy),
            colIndex: plainIdx,
            tableIndex: 0,
            detailLabel: 'Bawah->Atas',
          });
        }
        pos += 1;
      }
      return {
        kind: 'table' as const,
        displayAlpha,
        cipherTables: [cipherRow],
        steps,
        subtitle:
          mode === 'encrypt'
            ? 'Huruf baris atas (Asli) dipetakan ke baris bawah (Sandi) melalui fungsi linear modular.'
            : 'Huruf baris bawah (Sandi) dikembalikan ke baris atas (Asli) memakai invers perkalian modular.',
        badgeText:
          mode === 'encrypt'
            ? `E(x) = (${aVal}x + ${bVal}) mod ${mLen}`
            : `D(y) = ${aInv}(y - ${bVal}) mod ${mLen}`,
      };
    }

    if (algorithm === 'caesar') {
      if (!stageKey || (!stageKey.trim() && !lookup.has(' '))) {
        return {
          waitingHint:
            'Isi angka shift, huruf shift, atau kata kunci Caesar (atau klik Generate Key) untuk melihat visualisasi.',
        };
      }
      const stripped = stageKey.trim();
      const singleCand =
        stageKey.length === 1 ? stageKey : stripped.length === 1 ? stripped : '';

      let numericShift: number | null = null;
      if (stripped && /^[+-]?\d+$/.test(stripped)) {
        numericShift = mod(parseInt(stripped, 10), mLen);
      } else if (singleCand.length === 1) {
        const probe = caseStrategy === 'strict' ? singleCand : singleCand.toLowerCase();
        const found = lookup.get(probe);
        if (found === undefined) {
          return { errorHint: `Karakter shift '${singleCand}' tidak ada di Alphabet aktif.` };
        }
        numericShift = found;
      }

      if (numericShift !== null) {
        const signedStep = mode === 'encrypt' ? numericShift : -numericShift;
        const badgeLabel =
          signedStep >= 0 ? `+${signedStep}` : `${signedStep}`;
        const steps: ShiftStep[] = [];
        let pos = 0;
        for (const ch of Array.from(stageInput)) {
          const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
          const idx = lookup.get(probe);
          if (idx === undefined) continue;
          const outIdx = mod(idx + signedStep, mLen);
          steps.push({
            pos,
            srcDisplay: formatCellSymbol(ch, caseStrategy),
            dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
            srcIdx: idx,
            dstIdx: outIdx,
            shiftBadge: badgeLabel,
            chipMid: badgeLabel,
          });
          pos += 1;
        }
        return {
          kind: 'arc' as const,
          displayAlpha,
          steps,
          subtitle: 'Setiap karakter digeser sejauh nilai shift tetap di atas pita alfabet.',
          badgeText: `Shift ${badgeLabel} (mod ${mLen})`,
        };
      }

      // Keyed Caesar Monoalphabetic (2-Row Table matching friend's 01 Caesar Monoalphabetic)
      const kwSeen = new Set<string>();
      const kwChars: string[] = [];
      for (const ch of Array.from(stageKey)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        if (lookup.has(probe)) {
          if (!kwSeen.has(probe)) {
            kwSeen.add(probe);
            kwChars.push(probe);
          }
        } else if (!/\s/.test(ch)) {
          return { errorHint: `Karakter '${ch}' pada kata kunci Caesar tidak ada di Alphabet aktif.` };
        }
      }
      if (kwChars.length === 0) {
        return { waitingHint: 'Isi angka shift atau kata kunci Caesar.' };
      }
      let keyedList = [...kwChars, ...alphaChars.filter((c) => !kwSeen.has(c))];
      if (keyedList.every((c, i) => c === alphaChars[i])) {
        const fb = kwChars.length % mLen || 1;
        keyedList = [...keyedList.slice(fb), ...keyedList.slice(0, fb)];
      }
      const cipherRow = keyedList.map((c) => formatCellSymbol(c, caseStrategy));
      const steps: TableStep[] = [];
      let pos = 0;
      for (const ch of Array.from(stageInput)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        const idx = lookup.get(probe);
        if (idx === undefined) continue;
        if (mode === 'encrypt') {
          const outChar = keyedList[idx];
          steps.push({
            pos,
            srcDisplay: formatCellSymbol(ch, caseStrategy),
            dstDisplay: applyDisplayCase(ch, outChar, caseStrategy),
            colIndex: idx,
            tableIndex: 0,
            detailLabel: 'Atas->Bawah',
          });
        } else {
          const plainCol = keyedList.indexOf(probe);
          const safeCol = plainCol >= 0 ? plainCol : 0;
          steps.push({
            pos,
            srcDisplay: formatCellSymbol(ch, caseStrategy),
            dstDisplay: applyDisplayCase(ch, alphaChars[safeCol], caseStrategy),
            colIndex: safeCol,
            tableIndex: 0,
            detailLabel: 'Bawah->Atas',
          });
        }
        pos += 1;
      }
      return {
        kind: 'table' as const,
        displayAlpha,
        cipherTables: [cipherRow],
        steps,
        subtitle:
          mode === 'encrypt'
            ? 'Huruf baris atas (Asli) digantikan oleh huruf baris bawah (Sandi) pada kolom yang sama.'
            : 'Huruf baris bawah (Sandi) dikembalikan ke huruf baris atas (Asli) pada kolom yang sama.',
        badgeText: `Kunci: ${kwChars.map((c) => formatCellSymbol(c, caseStrategy)).join('')}`,
      };
    }

    if (algorithm === 'rot13') {
      if (rotVariant === 'rot18' && !customAlphaOverride) {
        const steps: ShiftStep[] = [];
        let pos = 0;
        for (const ch of Array.from(stageInput)) {
          const low = ch.toLowerCase();
          if (low >= 'a' && low <= 'z') {
            const sIdx = low.charCodeAt(0) - 97;
            const dIdx = (sIdx + 13) % 26;
            steps.push({
              pos,
              srcDisplay: ch.toUpperCase(),
              dstDisplay: applyDisplayCase(ch, String.fromCharCode(97 + dIdx), caseStrategy),
              srcIdx: sIdx,
              dstIdx: dIdx,
              shiftBadge: '+13',
              chipMid: '+13',
            });
            pos += 1;
          } else if (ch >= '0' && ch <= '9') {
            const dVal = ch.charCodeAt(0) - 48;
            const outVal = (dVal + 5) % 10;
            steps.push({
              pos,
              srcDisplay: ch,
              dstDisplay: String(outVal),
              srcIdx: 26 + dVal,
              dstIdx: 26 + outVal,
              shiftBadge: '+5',
              chipMid: '+5',
            });
            pos += 1;
          }
        }
        return {
          kind: 'arc' as const,
          displayAlpha,
          steps,
          subtitle: 'ROT18 memutar huruf A-Z sejauh +13 dan angka 0-9 sejauh +5 secara simetris.',
          badgeText: 'ROT18 (+13 Huruf / +5 Angka)',
        };
      }

      const defaultShift =
        rotVariant === 'rot5' && !customAlphaOverride
          ? 5
          : rotVariant === 'rot47' && !customAlphaOverride
            ? 47
            : Math.floor(mLen / 2);
      const parsedCustom =
        stageKey.trim() && /^[+-]?\d+$/.test(stageKey.trim())
          ? mod(parseInt(stageKey.trim(), 10), mLen)
          : defaultShift;
      const signed = mode === 'encrypt' ? parsedCustom : -parsedCustom;
      const lbl = signed >= 0 ? `+${signed}` : `${signed}`;
      const steps: ShiftStep[] = [];
      let pos = 0;
      for (const ch of Array.from(stageInput)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        const idx = lookup.get(probe);
        if (idx === undefined) continue;
        const outIdx = mod(idx + signed, mLen);
        steps.push({
          pos,
          srcDisplay: formatCellSymbol(ch, caseStrategy),
          dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
          srcIdx: idx,
          dstIdx: outIdx,
          shiftBadge: lbl,
          chipMid: lbl,
        });
        pos += 1;
      }
      return {
        kind: 'arc' as const,
        displayAlpha,
        steps,
        subtitle: 'Rotasi karakter sejauh setengah panjang alfabet aktif.',
        badgeText: `${rotVariant.toUpperCase()} (${lbl})`,
      };
    }

    if (algorithm === 'gronsfeld') {
      const stripped = stageKey.trim();
      if (!stripped) {
        return {
          waitingHint: 'Isi deret angka kunci Gronsfeld (atau klik Generate Key) untuk melihat lompatan pergeseran.',
        };
      }
      let shifts: number[] = [];
      if (stripped.includes(',') || stripped.includes(';')) {
        const parts = stripped.split(/[\s,;]+/).filter(Boolean);
        if (!parts.length || !parts.every((p) => /^[+-]?\d+$/.test(p))) {
          return { errorHint: 'Format angka koma Gronsfeld belum lengkap.' };
        }
        shifts = parts.map((p) => parseInt(p, 10));
      } else if (/^\d+$/.test(stripped.replace(/\s+/g, ''))) {
        shifts = Array.from(stripped.replace(/\s+/g, '')).map((d) => parseInt(d, 10));
      } else {
        for (const ch of Array.from(stageKey)) {
          const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
          if (lookup.has(probe)) shifts.push(lookup.get(probe)!);
          else if (!/\s/.test(ch)) {
            return { errorHint: `Karakter '${ch}' tidak ada pada Alphabet aktif.` };
          }
        }
      }
      if (shifts.length === 0) {
        return { waitingHint: 'Isi deret digit kunci Gronsfeld.' };
      }

      const sign = mode === 'encrypt' ? 1 : -1;
      const steps: ShiftStep[] = [];
      let pos = 0;
      for (const ch of Array.from(stageInput)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        const idx = lookup.get(probe);
        if (idx === undefined) continue;
        const rawS = shifts[pos % shifts.length] * sign;
        const outIdx = mod(idx + rawS, mLen);
        const badge = rawS >= 0 ? `+${rawS}` : `${rawS}`;
        steps.push({
          pos,
          srcDisplay: formatCellSymbol(ch, caseStrategy),
          dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
          srcIdx: idx,
          dstIdx: outIdx,
          shiftBadge: badge,
          chipMid: badge,
        });
        pos += 1;
      }
      return {
        kind: 'arc' as const,
        displayAlpha,
        steps,
        subtitle:
          mode === 'encrypt'
            ? 'Tiap huruf digeser maju sesuai digit kunci Gronsfeld secara berulang.'
            : 'Tiap huruf digeser mundur sesuai digit kunci Gronsfeld secara berulang.',
        badgeText: `Kunci Angka: ${shifts.join('')}`,
      };
    }

    // Vigenere, Beaufort, Autokey
    const vigVariant = String(options.variant || 'standard').toLowerCase();
    const isTrithemius = algorithm === 'vigenere' && vigVariant === 'trithemius';

    const keyIndices: number[] = [];
    const keySyms: string[] = [];
    if (!isTrithemius) {
      if (!stageKey.trim()) {
        return {
          waitingHint: `Isi kata kunci ${algoLabel} atau klik Generate Key untuk melihat lompatan pergeseran polialfabetik.`,
        };
      }
      for (const ch of Array.from(stageKey)) {
        const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
        if (lookup.has(probe)) {
          keyIndices.push(lookup.get(probe)!);
          keySyms.push(formatCellSymbol(probe, caseStrategy));
        } else if (!/\s/.test(ch)) {
          return { errorHint: `Karakter kunci '${ch}' tidak terdapat pada Alphabet aktif.` };
        }
      }
      if (keyIndices.length === 0) {
        return { waitingHint: `Isi kunci ${algoLabel} yang valid.` };
      }
    }

    const steps: ShiftStep[] = [];
    let pos = 0;
    const autoStream = [...keyIndices];
    const autoSyms = [...keySyms];

    for (const ch of Array.from(stageInput)) {
      const probe = caseStrategy === 'strict' ? ch : ch.toLowerCase();
      const idx = lookup.get(probe);
      if (idx === undefined) continue;

      if (isTrithemius) {
        const stepVal = (mode === 'encrypt' ? 1 : -1) * (pos % mLen);
        const outIdx = mod(idx + stepVal, mLen);
        const lbl = stepVal >= 0 ? `+${stepVal}` : `${stepVal}`;
        steps.push({
          pos,
          srcDisplay: formatCellSymbol(ch, caseStrategy),
          dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
          srcIdx: idx,
          dstIdx: outIdx,
          shiftBadge: lbl,
          chipMid: lbl,
        });
      } else if (algorithm === 'beaufort') {
        const kIdx = keyIndices[pos % keyIndices.length];
        const kSym = keySyms[pos % keySyms.length];
        const outIdx = mod(kIdx - idx, mLen);
        steps.push({
          pos,
          srcDisplay: formatCellSymbol(ch, caseStrategy),
          dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
          srcIdx: idx,
          dstIdx: outIdx,
          shiftBadge: `K:${kSym} (${kIdx}-${idx})`,
          chipMid: `K:${kSym}`,
        });
      } else if (algorithm === 'autokey') {
        const kIdx = autoStream[pos];
        const kSym = autoSyms[pos];
        const isPrimer = pos < keyIndices.length;
        const signed = mode === 'encrypt' ? kIdx : -kIdx;
        const outIdx = mod(idx + signed, mLen);
        if (mode === 'encrypt') {
          autoStream.push(idx);
          autoSyms.push(formatCellSymbol(probe, caseStrategy));
        } else {
          autoStream.push(outIdx);
          autoSyms.push(formatCellSymbol(alphaChars[outIdx], caseStrategy));
        }
        const sLbl = signed >= 0 ? `+${signed}` : `${signed}`;
        steps.push({
          pos,
          srcDisplay: formatCellSymbol(ch, caseStrategy),
          dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
          srcIdx: idx,
          dstIdx: outIdx,
          shiftBadge: `${isPrimer ? 'K' : 'A'}:${kSym} (${sLbl})`,
          chipMid: `${kSym} ${sLbl}`,
        });
      } else {
        // Vigenere standard / variant_beaufort
        const kIdx = keyIndices[pos % keyIndices.length];
        const kSym = keySyms[pos % keySyms.length];
        const sign =
          vigVariant === 'variant_beaufort'
            ? mode === 'encrypt'
              ? -1
              : 1
            : mode === 'encrypt'
              ? 1
              : -1;
        const signed = sign * kIdx;
        const outIdx = mod(idx + signed, mLen);
        const sLbl = signed >= 0 ? `+${signed}` : `${signed}`;
        steps.push({
          pos,
          srcDisplay: formatCellSymbol(ch, caseStrategy),
          dstDisplay: applyDisplayCase(ch, alphaChars[outIdx], caseStrategy),
          srcIdx: idx,
          dstIdx: outIdx,
          shiftBadge: `${kSym} (${sLbl})`,
          chipMid: `${kSym} ${sLbl}`,
        });
      }
      pos += 1;
    }

    return {
      kind: 'arc' as const,
      displayAlpha,
      steps,
      subtitle: isTrithemius
        ? 'Pergeseran progresif Trithemius bertambah 1 langkah pada setiap posisi karakter.'
        : algorithm === 'beaufort'
          ? 'Substitusi resiprokal Beaufort menghitung selisih indeks kunci dikurangi indeks teks (K - P) mod M.'
          : algorithm === 'autokey'
            ? 'Aliran kunci diawali kata kunci primer lalu disambung otomatis dengan karakter plaintext.'
            : 'Tiap karakter digeser secara periodik mengikuti indeks huruf pada kata kunci.',
      badgeText: isTrithemius ? 'Trithemius Progresif' : `Kunci: ${keySyms.join('')}`,
    };
  }, [algorithm, algoLabel, mode, stageKey, options, stageInput]);

  const copyStageResult = () => {
    if (!stageOutput) return;
    navigator.clipboard.writeText(stageOutput).then(() => {
      setCopiedStageOut(true);
      window.setTimeout(() => setCopiedStageOut(false), 1400);
    });
  };

  const renderBody = () => {
    if (computedClassic) {
      if ('waitingHint' in computedClassic && computedClassic.waitingHint) {
        return (
          <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
            {computedClassic.waitingHint}
          </div>
        );
      }
      if ('errorHint' in computedClassic && computedClassic.errorHint) {
        return (
          <div className="bg-[#24101C] border border-[#FDA4AF]/40 rounded-xl p-3 text-xs text-[#FDA4AF]">
            {computedClassic.errorHint}
          </div>
        );
      }
      if (computedClassic.kind === 'table') {
        return (
          <TwoRowTableVisualizer
            alphaChars={computedClassic.displayAlpha}
            cipherTables={computedClassic.cipherTables}
            steps={computedClassic.steps}
            mode={mode}
            subtitle={computedClassic.subtitle}
            badgeText={computedClassic.badgeText}
            hasInputText={stageInput.length > 0}
          />
        );
      }
      if (computedClassic.kind === 'arc') {
        return (
          <AlphabetArcVisualizer
            alphaChars={computedClassic.displayAlpha}
            steps={computedClassic.steps}
            subtitle={computedClassic.subtitle}
            badgeText={computedClassic.badgeText}
            hasInputText={stageInput.length > 0}
          />
        );
      }
    }

    if (algorithm === 'rail_fence') {
      const stripped = stageKey.trim();
      if (!stripped || !/^\d+$/.test(stripped) || parseInt(stripped, 10) < 2) {
        return (
          <div className="bg-[#0B0910] border border-[#9E7EB5]/20 rounded-xl p-3 text-xs text-[#ABA0B8]">
            Isi jumlah rel minimal 2 (atau klik Generate Key) untuk melihat jalur diagonal Rail Fence.
          </div>
        );
      }
      return (
        <RailFenceVisualizer
          rails={parseInt(stripped, 10)}
          offset={Number(options.offset) || 0}
          mode={mode}
          stageInput={stageInput}
          stageOutput={stageOutput}
        />
      );
    }

    if (algorithm === 'playfair') {
      return (
        <PlayfairVisualizer
          stageKey={stageKey}
          options={options}
          mode={mode}
          stageInput={stageInput}
        />
      );
    }

    if (algorithm === 'hill') {
      return (
        <HillVisualizer
          stageKey={stageKey}
          options={options}
          mode={mode}
          stageInput={stageInput}
        />
      );
    }

    if (algorithm === 'polyalphabetic') {
      return (
        <PolyalphabeticChainedVisualizer
          stageKey={stageKey}
          options={options}
          mode={mode}
          stageInput={stageInput}
          onUpdateOption={onUpdateOption}
        />
      );
    }

    if (algorithm === 'block_transposition') {
      return (
        <BlockTranspositionExcelVisualizer
          stageKey={stageKey}
          options={options}
          mode={mode}
          stageInput={stageInput}
          stageOutput={stageOutput}
        />
      );
    }

    if (algorithm === 'columnar_transposition') {
      return (
        <TranspositionVisualizer
          algorithm={algorithm}
          stageKey={stageKey}
          options={options}
          mode={mode}
          stageInput={stageInput}
          stageOutput={stageOutput}
        />
      );
    }

    if (
      algorithm === 'xor_stream' ||
      algorithm === 'aes_gcm' ||
      algorithm === 'chacha20_poly1305' ||
      algorithm === 'rsa_oaep'
    ) {
      return (
        <ModernStreamVisualizer
          algorithm={algorithm}
          mode={mode}
          stageKey={stageKey}
          options={options}
          stageInput={stageInput}
          stageOutput={stageOutput}
        />
      );
    }

    return null;
  };

  return (
    <div className="pt-2 border-t border-[#9E7EB5]/18 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-[11px] font-semibold uppercase tracking-[0.06em] text-[#C4A4DA]">
          Visualisasi Tahap · {algoLabel}
        </span>
        <button
          type="button"
          aria-expanded={!collapsed}
          onClick={() => setCollapsed((v) => !v)}
          className="crypto-focus font-mono text-[11px] min-h-[44px] px-3 rounded-lg bg-[#09080D] border border-[#9E7EB5]/20 text-[#ABA0B8] hover:text-[#F7F2FC] hover:border-[#C4A4DA]/40"
        >
          {collapsed ? 'Tampilkan Visualisasi' : 'Lipat Visualisasi'}
        </button>
      </div>

      {hasTrace && (
        <div className="bg-[#09080D] border border-[#9E7EB5]/20 rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="font-mono text-xs flex flex-wrap items-center gap-x-2.5 gap-y-1 min-w-0 flex-1">
            <span className="text-[#ABA0B8]">Input:</span>
            <span className="text-[#F7F2FC] font-semibold break-all max-w-[340px] truncate">
              {stageInput || '(kosong)'}
            </span>
            <span className="text-[#ABA0B8]">-&gt;</span>
            <span className="text-[#ABA0B8]">Output:</span>
            <span className="text-[#C4A4DA] font-bold break-all max-w-[360px] truncate">
              {stageOutput || '(kosong)'}
            </span>
          </div>

          {stageOutput && (
            <button
              type="button"
              onClick={copyStageResult}
              className="crypto-focus font-mono text-[11px] min-h-[44px] px-3 rounded-lg bg-[#15121C] border border-[#9E7EB5]/25 text-[#ABA0B8] hover:text-[#F7F2FC] shrink-0"
            >
              {copiedStageOut ? 'Tersalin' : 'Salin Tahap'}
            </button>
          )}
        </div>
      )}

      {!collapsed && renderBody()}
    </div>
  );
}
