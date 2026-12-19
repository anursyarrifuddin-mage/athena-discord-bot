import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { CryptoVisualizer } from './CryptoVisualizer';

interface LenisInstance {
  raf: (time: number) => void;
  resize: () => void;
  scrollTo?: (target: HTMLElement | number, options?: Record<string, unknown>) => void;
  destroy: () => void;
}

declare global {
  interface Window {
    Lenis?: new (options?: Record<string, unknown>) => LenisInstance;
  }
}

interface OptionChoice {
  value: string;
  label: string;
}

interface OptionFieldSchema {
  name: string;
  label: string;
  type: 'alphabet' | 'select' | 'short_text' | 'number' | 'text';
  default: string | number;
  placeholder?: string;
  choices?: OptionChoice[];
  max_length?: number;
  min?: number;
  max?: number;
}

interface AlphabetPresetItem {
  id: string;
  label: string;
  value: string;
}

interface AlgorithmInfo {
  id: string;
  label: string;
  category: string;
  description: string;
  key_placeholder: string;
  key_hint: string;
  key_type: string;
  produces_base64: boolean;
  is_modern: boolean;
  key_required: boolean;
  multiline_key: boolean;
  default_options?: Record<string, string | number>;
  option_fields?: OptionFieldSchema[];
}

interface PresetPipeline {
  id: string;
  name: string;
  description: string;
  stages: Array<{ algorithm: string; key: string; options?: Record<string, string | number> }>;
}

interface CryptoConfig {
  algorithms: AlgorithmInfo[];
  alphabet_presets?: AlphabetPresetItem[];
  presets: PresetPipeline[];
  rsa_max_plaintext_bytes: number;
  rsa_hash_max_bytes?: Record<string, number>;
}

interface RsaKeyPair {
  public_key: string;
  private_key: string;
}

interface StageItem {
  uid: string;
  algorithm: string;
  key: string;
  options: Record<string, string | number>;
  rsaPair?: RsaKeyPair;
}

interface TraceStepItem {
  step: number;
  stage_number: number;
  algorithm: string;
  label: string;
  output: string;
  byte_length: number;
}

interface StageIOTrace {
  input: string;
  output: string;
  byteLength: number;
  execStep: number;
}

interface ExecuteResponse {
  result: string;
  result_bytes: number[];
  trace: string[];
  trace_steps?: TraceStepItem[];
  detail?: string;
  stage_index?: number;
}

interface GenerateKeyResponse {
  algorithm: string;
  key: string | RsaKeyPair;
  detail?: string;
}

interface SelectOptionItem {
  value: string;
  label: string;
  subtitle?: string;
  group?: string;
  disabled?: boolean;
  disabledHint?: string;
}

interface AmethystSelectProps {
  id: string;
  labelId?: string;
  value: string;
  placeholder: string;
  options: SelectOptionItem[];
  onChange: (nextValue: string) => void;
  compact?: boolean;
}

const DEFAULT_ALPHABET = 'abcdefghijklmnopqrstuvwxyz';
const B64_STRICT_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=';
const B64URL_STRICT_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_=';
const HEX_ALPHABET = '0123456789abcdef';

function gcdInt(a: number, b: number): number {
  let x = Math.abs(a);
  let y = Math.abs(b);
  while (y !== 0) {
    const t = y;
    y = x % y;
    x = t;
  }
  return x;
}

function normalizeUniqueAlphabet(raw: string, caseStrategy: string): string {
  const strict = caseStrategy === 'strict';
  const seen = new Set<string>();
  const out: string[] = [];
  for (const ch of raw) {
    const norm = strict ? ch : ch.toLowerCase();
    if (!seen.has(norm)) {
      seen.add(norm);
      out.push(norm);
    }
  }
  return out.join('');
}

function computeCaesarBadge(
  key: string,
  options: Record<string, string | number>
): string | null {
  const caseSt = String(options.case_strategy || 'maintain');
  const rawAlpha = options.alphabet !== undefined ? String(options.alphabet) : DEFAULT_ALPHABET;
  const alpha = normalizeUniqueAlphabet(rawAlpha, caseSt);
  if (alpha.length < 2) return 'Alphabet < 2 karakter';

  const trimmed = key.trim();
  if (!key) return `M = ${alpha.length} simbol`;

  if (trimmed && /^[+-]?\d+$/.test(trimmed)) {
    const n = parseInt(trimmed, 10);
    const s = ((n % alpha.length) + alpha.length) % alpha.length;
    const first = alpha[0] === ' ' ? '␣' : alpha[0];
    const mappedRaw = alpha[s];
    const mapped = mappedRaw === ' ' ? '␣' : mappedRaw;
    return `${n} (${first} -> ${mapped})`;
  }

  const single = key.length === 1 ? key : trimmed.length === 1 ? trimmed : '';
  if (single.length === 1) {
    const probe = caseSt === 'strict' ? single : single.toLowerCase();
    const idx = alpha.indexOf(probe);
    if (idx >= 0) {
      const first = alpha[0] === ' ' ? '␣' : alpha[0];
      const mapped = alpha[idx] === ' ' ? '␣' : alpha[idx];
      return `shift +${idx} (${first} -> ${mapped})`;
    }
  }

  const kwChars = normalizeUniqueAlphabet(
    Array.from(key)
      .filter((c) => {
        const p = caseSt === 'strict' ? c : c.toLowerCase();
        return alpha.includes(p);
      })
      .join(''),
    caseSt
  );
  if (kwChars.length > 0) {
    return `Keyed Caesar (${kwChars.length}/${alpha.length} simbol)`;
  }
  return null;
}

function AmethystSelect({
  id,
  labelId,
  value,
  placeholder,
  options,
  onChange,
  compact = false,
}: AmethystSelectProps) {
  const [open, setOpen] = useState(false);
  const [flipUp, setFlipUp] = useState(false);
  const [activeIndex, setActiveIndex] = useState<number>(-1);
  const wrapRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const wheelStateRef = useRef<{ target: number; rafId: number }>({ target: 0, rafId: 0 });

  const selectedOption = useMemo(
    () => options.find((opt) => opt.value === value) || null,
    [options, value]
  );

  const groupedEntries = useMemo(() => {
    const ungrouped: Array<{ opt: SelectOptionItem; flatIdx: number }> = [];
    const groups = new Map<string, Array<{ opt: SelectOptionItem; flatIdx: number }>>();
    options.forEach((opt, flatIdx) => {
      if (!opt.group) {
        ungrouped.push({ opt, flatIdx });
      } else {
        const list = groups.get(opt.group) || [];
        list.push({ opt, flatIdx });
        groups.set(opt.group, list);
      }
    });
    return { ungrouped, groups };
  }, [options]);

  const findNextEnabledIndex = useCallback(
    (startIdx: number, delta: 1 | -1): number => {
      if (!options.length) return -1;
      let idx = startIdx;
      for (let step = 0; step < options.length; step += 1) {
        idx = (idx + delta + options.length) % options.length;
        if (!options[idx]?.disabled) return idx;
      }
      return -1;
    },
    [options]
  );

  const openMenu = useCallback(() => {
    if (triggerRef.current) {
      const rect = triggerRef.current.getBoundingClientRect();
      const spaceBelow = window.innerHeight - rect.bottom;
      setFlipUp(spaceBelow < 290 && rect.top > 310);
    }
    const currentIdx = options.findIndex((o) => o.value === value && !o.disabled);
    const firstEnabled = currentIdx >= 0 ? currentIdx : findNextEnabledIndex(-1, 1);
    setActiveIndex(firstEnabled);
    setOpen(true);
  }, [options, value, findNextEnabledIndex]);

  const closeMenu = useCallback((restoreFocus = false) => {
    setOpen(false);
    if (restoreFocus) {
      window.setTimeout(() => triggerRef.current?.focus(), 0);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onPointerDown);
    return () => document.removeEventListener('mousedown', onPointerDown);
  }, [open]);

  useEffect(() => {
    if (!open || activeIndex < 0 || !listRef.current) return;
    const activeEl = listRef.current.querySelector<HTMLElement>(`[data-opt-idx="${activeIndex}"]`);
    if (activeEl) {
      activeEl.scrollIntoView({ block: 'nearest' });
    }
  }, [open, activeIndex]);

  useEffect(() => {
    const menuEl = listRef.current;
    if (!open || !menuEl) return;

    const wheelState = wheelStateRef.current;
    wheelState.target = menuEl.scrollTop;

    const onWheel = (ev: WheelEvent) => {
      if (menuEl.scrollHeight <= menuEl.clientHeight) return;
      ev.preventDefault();
      ev.stopPropagation();
      if (!wheelState.rafId) {
        wheelState.target = menuEl.scrollTop;
      }
      const maxScroll = Math.max(0, menuEl.scrollHeight - menuEl.clientHeight);
      wheelState.target = Math.max(0, Math.min(maxScroll, wheelState.target + ev.deltaY));
      if (!wheelState.rafId) {
        const tick = () => {
          const diff = wheelState.target - menuEl.scrollTop;
          if (Math.abs(diff) < 0.6) {
            menuEl.scrollTop = wheelState.target;
            wheelState.rafId = 0;
            return;
          }
          menuEl.scrollTop += diff * 0.24;
          wheelState.rafId = window.requestAnimationFrame(tick);
        };
        wheelState.rafId = window.requestAnimationFrame(tick);
      }
    };

    menuEl.addEventListener('wheel', onWheel, { passive: false });

    let observer: IntersectionObserver | null = null;
    if ('IntersectionObserver' in window) {
      const optionRows = Array.from(menuEl.querySelectorAll<HTMLElement>('[data-opt-idx]'));
      const menuHeight = menuEl.clientHeight || 320;
      optionRows.forEach((row, idx) => {
        if (row.offsetTop > menuHeight + 12) {
          row.classList.add('crypto-opt-scroll-hidden');
        } else {
          row.style.setProperty('--opt-stagger', `${Math.min(idx * 18, 150)}ms`);
          row.classList.add('crypto-opt-stagger');
        }
      });

      observer = new IntersectionObserver(
        (entries) => {
          let batch = 0;
          entries.forEach((entry) => {
            if (!entry.isIntersecting) return;
            const target = entry.target as HTMLElement;
            if (target.classList.contains('crypto-opt-scroll-hidden')) {
              const delay = Math.min(batch * 24, 140);
              batch += 1;
              target.style.transitionDelay = `${delay}ms`;
              target.classList.remove('crypto-opt-scroll-hidden');
              target.classList.add('crypto-opt-scroll-visible');
              window.setTimeout(() => {
                target.style.transitionDelay = '0ms';
              }, delay + 260);
            }
            observer?.unobserve(target);
          });
        },
        { root: menuEl, threshold: 0.08 }
      );

      optionRows.forEach((row) => {
        if (row.classList.contains('crypto-opt-scroll-hidden')) {
          observer?.observe(row);
        }
      });
    }

    return () => {
      menuEl.removeEventListener('wheel', onWheel);
      if (wheelState.rafId) {
        window.cancelAnimationFrame(wheelState.rafId);
        wheelState.rafId = 0;
      }
      observer?.disconnect();
    };
  }, [open, options.length]);

  const commitSelection = useCallback(
    (idx: number) => {
      const target = options[idx];
      if (!target || target.disabled) return;
      onChange(target.value);
      closeMenu(true);
    },
    [options, onChange, closeMenu]
  );

  const handleKeyDown = useCallback(
    (ev: React.KeyboardEvent) => {
      if (!open) {
        if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp' || ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          openMenu();
        }
        return;
      }

      if (ev.key === 'Escape') {
        ev.preventDefault();
        closeMenu(true);
        return;
      }
      if (ev.key === 'Tab') {
        setOpen(false);
        return;
      }
      if (ev.key === 'ArrowDown') {
        ev.preventDefault();
        setActiveIndex((prev) => findNextEnabledIndex(prev < 0 ? -1 : prev, 1));
        return;
      }
      if (ev.key === 'ArrowUp') {
        ev.preventDefault();
        setActiveIndex((prev) => findNextEnabledIndex(prev < 0 ? 0 : prev, -1));
        return;
      }
      if (ev.key === 'Home') {
        ev.preventDefault();
        setActiveIndex(findNextEnabledIndex(-1, 1));
        return;
      }
      if (ev.key === 'End') {
        ev.preventDefault();
        setActiveIndex(findNextEnabledIndex(0, -1));
        return;
      }
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        if (activeIndex >= 0) commitSelection(activeIndex);
      }
    },
    [open, openMenu, closeMenu, findNextEnabledIndex, activeIndex, commitSelection]
  );

  const renderOptionRow = (opt: SelectOptionItem, flatIdx: number) => {
    const isSelected = opt.value === value;
    const isFocused = flatIdx === activeIndex;
    const isDisabled = Boolean(opt.disabled);

    return (
      <div
        key={`${id}-opt-${opt.value || 'empty'}`}
        id={`${id}-opt-${flatIdx}`}
        role="option"
        data-opt-idx={flatIdx}
        aria-selected={isSelected}
        aria-disabled={isDisabled}
        onMouseEnter={() => {
          if (!isDisabled) setActiveIndex(flatIdx);
        }}
        onClick={() => {
          if (!isDisabled) commitSelection(flatIdx);
        }}
        className={`crypto-opt-row px-3 py-2 rounded-lg flex items-start justify-between gap-2.5 select-none ${
          isDisabled
            ? 'opacity-40 cursor-not-allowed text-[#ABA0B8]'
            : isSelected
              ? 'cursor-pointer bg-gradient-to-r from-[#4C2365]/75 to-[#7F5D99]/40 border border-[#C4A4DA]/40 text-[#F7F2FC]'
              : isFocused
                ? 'cursor-pointer bg-[#4C2365]/40 text-[#F7F2FC] translate-x-[3px]'
                : 'cursor-pointer text-[#F7F2FC] hover:bg-[#4C2365]/35 hover:translate-x-[3px]'
        }`}
      >
        <div className="min-w-0 flex-1">
          <div className={`${compact ? 'text-xs' : 'text-[13.5px]'} font-medium leading-snug break-words`}>
            {opt.label}
          </div>
          {opt.subtitle && (
            <div className="font-mono text-[11px] text-[#ABA0B8] mt-0.5 leading-relaxed break-words">
              {opt.subtitle}
            </div>
          )}
          {isDisabled && opt.disabledHint && (
            <div className="font-mono text-[10.5px] text-[#FDA4AF] mt-0.5">
              {opt.disabledHint}
            </div>
          )}
        </div>
        {isSelected && (
          <svg
            width="15"
            height="15"
            viewBox="0 0 24 24"
            fill="none"
            stroke="#C4A4DA"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            className="shrink-0 mt-0.5"
          >
            <polyline points="20 6 9 17 4 12" />
          </svg>
        )}
      </div>
    );
  };

  return (
    <div ref={wrapRef} className="relative w-full" onKeyDown={handleKeyDown}>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-labelledby={labelId ? `${labelId} ${id}` : undefined}
        aria-controls={open ? `${id}-listbox` : undefined}
        onClick={() => (open ? closeMenu(false) : openMenu())}
        className={`crypto-focus w-full min-h-[44px] ${
          compact ? 'px-3 py-1.5' : 'px-3.5 py-2'
        } rounded-lg bg-[#09080D] border text-left flex items-center justify-between gap-2 transition-all ${
          open
            ? 'border-[#C4A4DA] shadow-[0_0_0_3px_rgba(196,164,218,0.16)]'
            : 'border-[#9E7EB5]/25 hover:border-[#C4A4DA]/50 hover:bg-[#0D0B13]'
        }`}
      >
        <div className="min-w-0 flex-1">
          <span
            className={`block ${compact ? 'text-xs' : 'text-sm'} truncate ${
              selectedOption && selectedOption.value !== ''
                ? 'text-[#F7F2FC] font-medium'
                : 'text-[#ABA0B8]'
            }`}
          >
            {selectedOption ? selectedOption.label : placeholder}
          </span>
          {selectedOption?.subtitle && (
            <span className="block font-mono text-[11px] text-[#ABA0B8] truncate mt-0.5">
              {selectedOption.subtitle}
            </span>
          )}
        </div>
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="#C4A4DA"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
          className={`shrink-0 transition-transform duration-200 ${open ? 'rotate-180' : ''}`}
        >
          <polyline points="6 9 12 15 18 9" />
        </svg>
      </button>

      {open && (
        <div
          ref={listRef}
          id={`${id}-listbox`}
          role="listbox"
          tabIndex={-1}
          data-lenis-prevent
          aria-activedescendant={activeIndex >= 0 ? `${id}-opt-${activeIndex}` : undefined}
          className={`crypto-pop crypto-scroll absolute left-0 right-0 z-50 bg-[#120F18] border border-[#C4A4DA]/40 rounded-xl p-1.5 shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_22px_54px_rgba(0,0,0,0.86)] max-h-[320px] overflow-y-auto overscroll-contain space-y-0.5 ${
            flipUp ? 'bottom-[calc(100%+8px)] origin-bottom' : 'top-[calc(100%+8px)] origin-top'
          }`}
        >
          {groupedEntries.ungrouped.map(({ opt, flatIdx }) => renderOptionRow(opt, flatIdx))}

          {Array.from(groupedEntries.groups.entries()).map(([groupName, entries], grpIdx) => (
            <div
              key={groupName}
              role="group"
              aria-label={groupName}
              className={
                grpIdx > 0 || groupedEntries.ungrouped.length > 0
                  ? 'pt-1.5 mt-1.5 border-t border-[#9E7EB5]/18 space-y-0.5'
                  : 'space-y-0.5'
              }
            >
              <div className="px-3 py-1 font-mono text-[10.5px] font-semibold uppercase tracking-[0.07em] text-[#C4A4DA]">
                {groupName}
              </div>
              {entries.map(({ opt, flatIdx }) => renderOptionRow(opt, flatIdx))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

let stageCounter = 1;
function createStage(
  algorithm = '',
  key = '',
  options: Record<string, string | number> = {}
): StageItem {
  stageCounter += 1;
  return { uid: `stage-${stageCounter}`, algorithm, key, options: { ...options } };
}

function classicStageSupportsEncodedOutput(
  stage: StageItem,
  algoInfo: AlgorithmInfo | null,
  encoding: string
): boolean {
  if (!algoInfo) return true;
  if (algoInfo.is_modern) return true;
  const algo = stage.algorithm;
  const opts = stage.options || {};

  if (algo === 'rail_fence') return true;
  if (algo === 'block_transposition' || algo === 'columnar_transposition') {
    return String(opts.pad_mode || 'pad') === 'none';
  }

  const subIds = new Set([
    'caesar',
    'rot13',
    'atbash',
    'affine',
    'vigenere',
    'beaufort',
    'autokey',
    'gronsfeld',
    'polyalphabetic',
  ]);
  if (!subIds.has(algo)) return false;

  if (String(opts.foreign_chars || 'include') === 'ignore') return false;
  const caseSt = String(opts.case_strategy || 'maintain');
  const rawAlpha = opts.alphabet !== undefined ? String(opts.alphabet) : DEFAULT_ALPHABET;
  const normAlpha = normalizeUniqueAlphabet(rawAlpha, caseSt);
  if (normAlpha.length < 2) return false;

  if (encoding === 'hex') {
    const lowerSet = new Set(Array.from(normAlpha).map((c) => c.toLowerCase()));
    return Array.from(HEX_ALPHABET).every((c) => lowerSet.has(c));
  }

  if (caseSt !== 'strict') return false;
  const req = encoding === 'base64url' ? B64URL_STRICT_ALPHABET : B64_STRICT_ALPHABET;
  const alphaSet = new Set(Array.from(normAlpha));
  return Array.from(req).every((c) => alphaSet.has(c));
}

export function CryptoView() {
  const [config, setConfig] = useState<CryptoConfig | null>(null);
  const [loadingConfig, setLoadingConfig] = useState(true);
  const [configError, setConfigError] = useState<string | null>(null);

  const [mode, setMode] = useState<'encrypt' | 'decrypt'>('encrypt');
  const [inputText, setInputText] = useState('');
  const [outputText, setOutputText] = useState('');
  const [stages, setStages] = useState<StageItem[]>(() => [createStage('', '')]);
  const [selectedPreset, setSelectedPreset] = useState('');
  const [advancedOpenMap, setAdvancedOpenMap] = useState<Record<string, boolean>>({});

  const [executing, setExecuting] = useState(false);
  const [generatingStageUid, setGeneratingStageUid] = useState<string | null>(null);
  const [generatingAll, setGeneratingAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorStageIndex, setErrorStageIndex] = useState<number | null>(null);
  const [stageTraceMap, setStageTraceMap] = useState<Record<number, StageIOTrace>>({});
  const [copiedToken, setCopiedToken] = useState<string | null>(null);

  const stagesEndRef = useRef<HTMLDivElement>(null);
  const lenisRef = useRef<LenisInstance | null>(null);
  const revealedUidsRef = useRef<Set<string>>(new Set());
  const [swappedUids, setSwappedUids] = useState<string[]>([]);

  const loadConfig = useCallback(() => {
    setLoadingConfig(true);
    setConfigError(null);
    fetch('/api/crypto/config')
      .then(async (resp) => {
        if (!resp.ok) {
          throw new Error(`HTTP ${resp.status}`);
        }
        const data: CryptoConfig = await resp.json();
        setConfig(data);
      })
      .catch(() => {
        setConfigError(
          'Tidak dapat memuat daftar algoritma dari server. Pastikan layanan FastAPI aktif lalu muat ulang.'
        );
      })
      .finally(() => {
        setLoadingConfig(false);
      });
  }, []);

  useEffect(() => {
    loadConfig();
  }, [loadConfig]);

  useEffect(() => {
    if (typeof window.Lenis === 'function') {
      let rafId = 0;
      let lenis: LenisInstance | null = null;
      try {
        lenis = new window.Lenis({
          duration: 1.1,
          smoothWheel: true,
          wheelMultiplier: 1,
          lerp: 0.09,
        });
        lenisRef.current = lenis;
        const step = (time: number) => {
          lenis?.raf(time);
          rafId = window.requestAnimationFrame(step);
        };
        rafId = window.requestAnimationFrame(step);
      } catch {
        lenisRef.current = null;
      }

      return () => {
        if (rafId) window.cancelAnimationFrame(rafId);
        lenis?.destroy();
        lenisRef.current = null;
      };
    }

    let targetY = window.scrollY;
    let wheelRaf = 0;
    const onWindowWheel = (ev: WheelEvent) => {
      if (ev.defaultPrevented || ev.ctrlKey) return;
      const targetEl = ev.target as HTMLElement | null;
      if (targetEl?.closest('[data-lenis-prevent]')) return;
      const maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      if (maxScroll <= 0) return;
      ev.preventDefault();
      if (!wheelRaf) targetY = window.scrollY;
      targetY = Math.max(0, Math.min(maxScroll, targetY + ev.deltaY));
      if (!wheelRaf) {
        const tick = () => {
          const current = window.scrollY;
          const diff = targetY - current;
          if (Math.abs(diff) < 0.75) {
            window.scrollTo(0, targetY);
            wheelRaf = 0;
            return;
          }
          window.scrollTo(0, current + diff * 0.11);
          wheelRaf = window.requestAnimationFrame(tick);
        };
        wheelRaf = window.requestAnimationFrame(tick);
      }
    };
    window.addEventListener('wheel', onWindowWheel, { passive: false });
    return () => {
      window.removeEventListener('wheel', onWindowWheel);
      if (wheelRaf) window.cancelAnimationFrame(wheelRaf);
    };
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      lenisRef.current?.resize();
    }, 50);
    return () => window.clearTimeout(timer);
  }, [loadingConfig, stages, advancedOpenMap, stageTraceMap, mode]);

  useEffect(() => {
    if (loadingConfig || !config) return;

    const nodes = Array.from(document.querySelectorAll<HTMLElement>('[data-scroll-reveal]'));
    if (!nodes.length) return;

    if (!('IntersectionObserver' in window)) {
      nodes.forEach((el) => {
        const uid = el.getAttribute('data-scroll-reveal') || '';
        if (uid) revealedUidsRef.current.add(uid);
        el.classList.remove('crypto-scroll-hidden');
        el.classList.add('crypto-scroll-visible', 'crypto-revealed');
      });
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        let localIdx = 0;
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const el = entry.target as HTMLElement;
          const uid = el.getAttribute('data-scroll-reveal') || '';
          if (uid) revealedUidsRef.current.add(uid);
          const delayMs = Math.min(260, (localIdx % 5) * 55);
          localIdx += 1;
          el.style.transitionDelay = `${delayMs}ms`;
          window.requestAnimationFrame(() => {
            el.classList.remove('crypto-scroll-hidden');
            el.classList.add('crypto-scroll-visible');
          });
          window.setTimeout(() => {
            el.style.transitionDelay = '0ms';
            el.classList.add('crypto-revealed');
          }, delayMs + 580);
          observer.unobserve(el);
        });
      },
      { threshold: 0.06, rootMargin: '0px 0px -24px 0px' }
    );

    nodes.forEach((el) => {
      const uid = el.getAttribute('data-scroll-reveal') || '';
      if (uid && revealedUidsRef.current.has(uid)) {
        el.classList.remove('crypto-scroll-hidden');
        el.classList.add('crypto-scroll-visible', 'crypto-revealed');
      } else {
        observer.observe(el);
      }
    });

    return () => observer.disconnect();
  }, [loadingConfig, config, stages]);

  const algoMap = useMemo(() => {
    const map = new Map<string, AlgorithmInfo>();
    if (config) {
      for (const item of config.algorithms) {
        map.set(item.id, item);
      }
    }
    return map;
  }, [config]);

  const alphabetPresets = useMemo<AlphabetPresetItem[]>(
    () =>
      config?.alphabet_presets || [
        { id: 'az', label: 'a-z (26)', value: DEFAULT_ALPHABET },
        { id: 'az09', label: 'a-z0-9 (36)', value: 'abcdefghijklmnopqrstuvwxyz0123456789' },
        { id: 'az_space', label: 'a-z + spasi (27)', value: 'abcdefghijklmnopqrstuvwxyz ' },
        { id: 'base64', label: 'Base64 (65)', value: B64_STRICT_ALPHABET },
        {
          id: 'ascii95',
          label: 'ASCII (95)',
          value: Array.from({ length: 95 }, (_, i) => String.fromCharCode(32 + i)).join(''),
        },
      ],
    [config]
  );

  const presetSelectOptions = useMemo<SelectOptionItem[]>(() => {
    const base: SelectOptionItem[] = [{ value: '', label: 'Susun manual (tanpa preset)' }];
    if (!config) return base;
    for (const preset of config.presets) {
      base.push({
        value: preset.id,
        label: preset.name,
        subtitle: preset.description,
      });
    }
    return base;
  }, [config]);

  const firstStageIsRsaEncrypt =
    mode === 'encrypt' && stages.length > 0 && stages[0].algorithm === 'rsa_oaep';
  const firstRsaHash = String(stages[0]?.options?.hash_algo || 'sha256').toLowerCase();
  const rsaMaxBytes =
    config?.rsa_hash_max_bytes?.[firstRsaHash] ?? config?.rsa_max_plaintext_bytes ?? 190;
  const inputBytes = useMemo(() => new TextEncoder().encode(inputText).length, [inputText]);

  const hasLaterRsaEncrypt =
    mode === 'encrypt' && stages.slice(1).some((s) => s.algorithm === 'rsa_oaep');
  const rsaByteExceeded = firstStageIsRsaEncrypt && inputBytes > rsaMaxBytes;

  const getPriorEncodedProducer = useCallback(
    (stageIndex: number): { info: AlgorithmInfo; encoding: string } | null => {
      let latest: { info: AlgorithmInfo; encoding: string } | null = null;
      for (let i = 0; i < stageIndex; i += 1) {
        const prev = stages[i];
        if (!prev?.algorithm) continue;
        const info = algoMap.get(prev.algorithm);
        if (info?.produces_base64) {
          latest = {
            info,
            encoding: String(prev.options?.output_encoding || 'base64').toLowerCase(),
          };
        }
      }
      return latest;
    },
    [stages, algoMap]
  );

  const isStageCurrentlyIncompatible = useCallback(
    (stageIndex: number, stage: StageItem): boolean => {
      if (!stage.algorithm) return false;
      const prior = getPriorEncodedProducer(stageIndex);
      if (!prior) return false;
      const info = algoMap.get(stage.algorithm) || null;
      return !classicStageSupportsEncodedOutput(stage, info, prior.encoding);
    },
    [getPriorEncodedProducer, algoMap]
  );

  const buildStageOptions = useCallback(
    (stageIndex: number): SelectOptionItem[] => {
      const opts: SelectOptionItem[] = [
        { value: '', label: `Pilih algoritma untuk Tahap ${stageIndex + 1}` },
      ];
      if (!config) return opts;
      const prior = getPriorEncodedProducer(stageIndex);
      for (const item of config.algorithms) {
        const hardBlocked = Boolean(
          prior && !item.is_modern && (item.id === 'playfair' || item.id === 'hill')
        );
        opts.push({
          value: item.id,
          label: item.label,
          group: item.category || 'Algoritma',
          disabled: hardBlocked,
          disabledHint: hardBlocked
            ? 'Matriks Playfair/Hill tidak memuat simbol Base64'
            : undefined,
        });
      }
      return opts;
    },
    [config, getPriorEncodedProducer]
  );

  const isStageKeyRequired = useCallback(
    (stage: StageItem): boolean => {
      if (!stage.algorithm) return false;
      const info = algoMap.get(stage.algorithm);
      if (!info || !info.key_required) return false;
      if (stage.algorithm === 'vigenere' && String(stage.options?.variant || 'standard') === 'trithemius') {
        return false;
      }
      return true;
    },
    [algoMap]
  );

  const isStageKeyFilled = useCallback(
    (stage: StageItem): boolean => {
      if (!isStageKeyRequired(stage)) return true;
      const acceptsRawSpace =
        stage.algorithm === 'caesar' &&
        stage.key.length > 0 &&
        String(stage.options?.alphabet ?? DEFAULT_ALPHABET).includes(' ');
      return acceptsRawSpace || stage.key.trim().length > 0;
    },
    [isStageKeyRequired]
  );

  const switchModeWithRsaSync = useCallback((nextMode: 'encrypt' | 'decrypt') => {
    setMode(nextMode);
    setError(null);
    setErrorStageIndex(null);
    setStages((prev) =>
      prev.map((st) => {
        if (st.algorithm === 'rsa_oaep' && st.rsaPair) {
          const nextKey = nextMode === 'encrypt' ? st.rsaPair.public_key : st.rsaPair.private_key;
          return { ...st, key: nextKey };
        }
        return st;
      })
    );
  }, []);

  const markCopied = useCallback((token: string, value: string) => {
    if (!value) return;
    navigator.clipboard.writeText(value).then(() => {
      setCopiedToken(token);
      window.setTimeout(() => {
        setCopiedToken((curr) => (curr === token ? null : curr));
      }, 1600);
    });
  }, []);

  const toggleAdvanced = useCallback((uid: string) => {
    setAdvancedOpenMap((prev) => ({ ...prev, [uid]: !prev[uid] }));
  }, []);

  const handlePresetChange = useCallback(
    (presetId: string) => {
      setSelectedPreset(presetId);
      setError(null);
      setErrorStageIndex(null);
      setStageTraceMap({});
      setOutputText('');
      if (!presetId) return;
      const preset = config?.presets.find((p) => p.id === presetId);
      if (preset) {
        setStages(
          preset.stages.map((s) => {
            const defaults = algoMap.get(s.algorithm)?.default_options || {};
            return createStage(s.algorithm, s.key, { ...defaults, ...(s.options || {}) });
          })
        );
      }
    },
    [config, algoMap]
  );

  const addStage = useCallback(() => {
    setSelectedPreset('');
    setStages((prev) => [...prev, createStage('', '')]);
    window.setTimeout(() => {
      lenisRef.current?.resize();
      if (stagesEndRef.current) {
        if (lenisRef.current?.scrollTo) {
          const rect = stagesEndRef.current.getBoundingClientRect();
          if (rect.bottom > window.innerHeight - 24) {
            lenisRef.current.scrollTo(
              window.scrollY + (rect.bottom - window.innerHeight) + 96,
              { duration: 0.75 }
            );
          }
        } else {
          stagesEndRef.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
      }
    }, 70);
  }, []);

  const removeStage = useCallback((index: number) => {
    setSelectedPreset('');
    setError(null);
    setErrorStageIndex(null);
    setStages((prev) =>
      prev.length <= 1 ? [createStage('', '')] : prev.filter((_, i) => i !== index)
    );
  }, []);

  const moveStage = useCallback((index: number, direction: 'up' | 'down') => {
    setSelectedPreset('');
    setError(null);
    setErrorStageIndex(null);
    setStages((prev) => {
      const target = direction === 'up' ? index - 1 : index + 1;
      if (target < 0 || target >= prev.length) return prev;
      const next = [...prev];
      const movedPair = [next[index].uid, next[target].uid];
      [next[index], next[target]] = [next[target], next[index]];
      setSwappedUids(movedPair);
      window.setTimeout(() => setSwappedUids([]), 340);
      return next;
    });
  }, []);

  const updateStageAlgorithm = useCallback(
    (index: number, algorithm: string) => {
      setSelectedPreset('');
      setError(null);
      setErrorStageIndex(null);
      const defaults = algoMap.get(algorithm)?.default_options || {};
      setStages((prev) => {
        const next = [...prev];
        next[index] = {
          ...next[index],
          algorithm,
          key: '',
          options: { ...defaults },
          rsaPair: undefined,
        };
        return next;
      });
    },
    [algoMap]
  );

  const updateStageKey = useCallback((index: number, key: string) => {
    setError(null);
    setErrorStageIndex(null);
    setStages((prev) => {
      const next = [...prev];
      next[index] = { ...next[index], key };
      return next;
    });
  }, []);

  const updateStageOption = useCallback(
    (index: number, optName: string, optValue: string | number) => {
      setError(null);
      setErrorStageIndex(null);
      setStages((prev) => {
        const next = [...prev];
        const curr = next[index];
        if (!curr) return prev;
        next[index] = {
          ...curr,
          options: { ...curr.options, [optName]: optValue },
        };
        return next;
      });
    },
    []
  );

  const autoAdaptStageForEncodedInput = useCallback((index: number, encoding: string) => {
    setError(null);
    setErrorStageIndex(null);
    setStages((prev) => {
      const next = [...prev];
      const curr = next[index];
      if (!curr) return prev;
      if (curr.algorithm === 'block_transposition' || curr.algorithm === 'columnar_transposition') {
        next[index] = {
          ...curr,
          options: { ...curr.options, pad_mode: 'none' },
        };
        return next;
      }
      if (encoding === 'hex') {
        next[index] = {
          ...curr,
          options: {
            ...curr.options,
            alphabet: HEX_ALPHABET,
            case_strategy: 'ignore',
            foreign_chars: 'include',
          },
        };
      } else {
        const targetAlpha =
          encoding === 'base64url' ? B64URL_STRICT_ALPHABET : B64_STRICT_ALPHABET;
        next[index] = {
          ...curr,
          options: {
            ...curr.options,
            alphabet: targetAlpha,
            case_strategy: 'strict',
            foreign_chars: 'include',
          },
        };
      }
      return next;
    });
  }, []);

  const resetStageOptions = useCallback(
    (index: number) => {
      setError(null);
      setErrorStageIndex(null);
      setStages((prev) => {
        const next = [...prev];
        const curr = next[index];
        if (!curr) return prev;
        const defaults = algoMap.get(curr.algorithm)?.default_options || {};
        next[index] = { ...curr, options: { ...defaults } };
        return next;
      });
    },
    [algoMap]
  );

  const stepCaesarShift = useCallback((index: number, delta: 1 | -1) => {
    setError(null);
    setErrorStageIndex(null);
    setStages((prev) => {
      const next = [...prev];
      const curr = next[index];
      if (!curr) return prev;
      const trimmed = curr.key.trim();
      const baseNum = trimmed && /^[+-]?\d+$/.test(trimmed) ? parseInt(trimmed, 10) : 0;
      let nextVal = baseNum + delta;
      if (nextVal === 0) nextVal += delta;
      next[index] = { ...curr, key: String(nextVal) };
      return next;
    });
  }, []);

  const requestGeneratedKey = useCallback(
    async (
      algoId: string,
      stageOpts: Record<string, string | number>
    ): Promise<string | RsaKeyPair> => {
      const resp = await fetch('/api/crypto/generate-key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ algorithm: algoId, options: stageOpts }),
      });
      const data: GenerateKeyResponse = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || 'Gagal membuat kunci acak');
      }
      return data.key;
    },
    []
  );

  const generateKeyForStage = useCallback(
    async (index: number) => {
      const target = stages[index];
      if (!target?.algorithm) return;
      if (!isStageKeyRequired(target)) return;

      setGeneratingStageUid(target.uid);
      setError(null);
      setErrorStageIndex(null);
      try {
        const generated = await requestGeneratedKey(target.algorithm, target.options);
        setStages((prev) =>
          prev.map((item, idx) => {
            if (idx !== index) return item;
            if (typeof generated === 'string') {
              return { ...item, key: generated, rsaPair: undefined };
            }
            return {
              ...item,
              rsaPair: generated,
              key: mode === 'encrypt' ? generated.public_key : generated.private_key,
            };
          })
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Gagal membuat kunci acak');
      } finally {
        setGeneratingStageUid(null);
      }
    },
    [stages, isStageKeyRequired, mode, requestGeneratedKey]
  );

  const generateAllMissingKeys = useCallback(async () => {
    const indicesToFill = stages
      .map((st, idx) => {
        if (!st.algorithm || !isStageKeyRequired(st) || isStageKeyFilled(st)) return -1;
        return idx;
      })
      .filter((idx) => idx >= 0);

    if (indicesToFill.length === 0) return;

    setGeneratingAll(true);
    setError(null);
    setErrorStageIndex(null);
    try {
      const results = await Promise.all(
        indicesToFill.map(async (idx) => ({
          idx,
          generated: await requestGeneratedKey(stages[idx].algorithm, stages[idx].options),
        }))
      );
      setStages((prev) => {
        const next = [...prev];
        for (const { idx, generated } of results) {
          if (!next[idx]) continue;
          if (typeof generated === 'string') {
            next[idx] = { ...next[idx], key: generated, rsaPair: undefined };
          } else {
            next[idx] = {
              ...next[idx],
              rsaPair: generated,
              key: mode === 'encrypt' ? generated.public_key : generated.private_key,
            };
          }
        }
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Gagal membuat kunci acak untuk seluruh tahap');
    } finally {
      setGeneratingAll(false);
    }
  }, [stages, isStageKeyRequired, isStageKeyFilled, mode, requestGeneratedKey]);

  const hasEmptyRequiredKeys = useMemo(
    () => stages.some((st) => Boolean(st.algorithm && isStageKeyRequired(st) && !isStageKeyFilled(st))),
    [stages, isStageKeyRequired, isStageKeyFilled]
  );

  const hasCompatibilityViolation = useMemo(
    () => stages.some((st, idx) => isStageCurrentlyIncompatible(idx, st)),
    [stages, isStageCurrentlyIncompatible]
  );

  // Calm status summary for incomplete inputs so real-time typing never flashes noisy red alerts prematurely.
  const waitingStatusMessage = useMemo<string | null>(() => {
    if (inputText.length === 0) {
      return 'Ketik teks di panel kiri untuk memulai proses real-time.';
    }
    const ordered =
      mode === 'encrypt'
        ? stages.map((s, idx) => ({ s, idx }))
        : [...stages.map((s, idx) => ({ s, idx }))].reverse();

    for (const { s, idx } of ordered) {
      if (!s.algorithm) {
        return `Pilih algoritma pada Tahap ${idx + 1} di bawah untuk menampilkan hasil akhir.`;
      }
      if (isStageCurrentlyIncompatible(idx, s)) {
        return `Sesuaikan kompatibilitas encoding pada Tahap ${idx + 1} di bawah.`;
      }
      if (!isStageKeyFilled(s)) {
        const label = algoMap.get(s.algorithm)?.label || s.algorithm;
        return `Menunggu kunci pada Tahap ${idx + 1} (${label}). Isi kunci atau klik Generate Key.`;
      }
    }
    return null;
  }, [inputText, mode, stages, isStageCurrentlyIncompatible, isStageKeyFilled, algoMap]);

  // Real-time debounced pipeline execution (runs full pipeline when complete, or ready prefix for live per-stage visualizers).
  useEffect(() => {
    if (!config) return;

    if (inputText.length === 0) {
      setExecuting(false);
      setOutputText('');
      setStageTraceMap({});
      setError(null);
      setErrorStageIndex(null);
      return;
    }

    if (rsaByteExceeded) {
      setExecuting(false);
      setOutputText('');
      setError(
        `Ukuran plaintext (${inputBytes} byte) melebihi batas ${rsaMaxBytes} byte untuk RSA-OAEP-2048.`
      );
      setErrorStageIndex(0);
      return;
    }

    let readyCount = 0;
    if (mode === 'encrypt') {
      for (let i = 0; i < stages.length; i += 1) {
        const st = stages[i];
        if (!st.algorithm || !isStageKeyFilled(st) || isStageCurrentlyIncompatible(i, st)) break;
        readyCount += 1;
      }
    } else {
      for (let i = stages.length - 1; i >= 0; i -= 1) {
        const st = stages[i];
        if (!st.algorithm || !isStageKeyFilled(st) || isStageCurrentlyIncompatible(i, st)) break;
        readyCount += 1;
      }
    }

    if (readyCount === 0) {
      setExecuting(false);
      setOutputText('');
      setStageTraceMap({});
      setError(null);
      setErrorStageIndex(null);
      return;
    }

    const origOffset = mode === 'encrypt' ? 0 : stages.length - readyCount;
    const subsetStages = stages.slice(origOffset, origOffset + readyCount);
    const isFullPipeline = readyCount === stages.length && !hasCompatibilityViolation;

    const controller = new AbortController();
    setExecuting(true);

    const timerId = window.setTimeout(async () => {
      try {
        const resp = await fetch('/api/crypto/execute', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: controller.signal,
          body: JSON.stringify({
            text: inputText,
            mode,
            stages: subsetStages.map((s) => ({
              algorithm: s.algorithm,
              key: s.key,
              options: s.options,
            })),
          }),
        });
        const data: ExecuteResponse = await resp.json();
        if (controller.signal.aborted) return;

        if (!resp.ok) {
          if (typeof data.stage_index === 'number') {
            setErrorStageIndex(origOffset + data.stage_index);
          } else {
            setErrorStageIndex(null);
          }
          setOutputText('');
          setError(data.detail || 'Gagal memproses pipeline kriptografi');
          return;
        }

        setError(null);
        setErrorStageIndex(null);
        setOutputText(isFullPipeline ? data.result : '');

        const nextTraceMap: Record<number, StageIOTrace> = {};
        if (Array.isArray(data.trace_steps) && data.trace_steps.length > 1) {
          for (let k = 1; k < data.trace_steps.length; k += 1) {
            const prevOut = data.trace_steps[k - 1]?.output ?? '';
            const cur = data.trace_steps[k];
            const mappedOrigIdx = origOffset + (cur.stage_number - 1);
            nextTraceMap[mappedOrigIdx] = {
              input: prevOut,
              output: cur.output,
              byteLength: cur.byte_length,
              execStep: cur.step,
            };
          }
        }
        setStageTraceMap(nextTraceMap);
      } catch (err) {
        if (controller.signal.aborted) return;
        setOutputText('');
        setError(err instanceof Error ? err.message : 'Terjadi kesalahan saat menghubungi server.');
      } finally {
        if (!controller.signal.aborted) {
          setExecuting(false);
        }
      }
    }, 115);

    return () => {
      window.clearTimeout(timerId);
      controller.abort();
    };
  }, [
    config,
    inputText,
    mode,
    stages,
    rsaByteExceeded,
    inputBytes,
    rsaMaxBytes,
    isStageKeyFilled,
    isStageCurrentlyIncompatible,
    hasCompatibilityViolation,
  ]);

  const handleReverseTest = useCallback(() => {
    if (!outputText) return;
    const nextMode = mode === 'encrypt' ? 'decrypt' : 'encrypt';
    setInputText(outputText);
    setOutputText('');
    setStageTraceMap({});
    switchModeWithRsaSync(nextMode);
  }, [outputText, mode, switchModeWithRsaSync]);

  const outputBytes = useMemo(() => new TextEncoder().encode(outputText).length, [outputText]);

  const isStageOptionsModified = useCallback((stage: StageItem, algoInfo: AlgorithmInfo | null) => {
    if (!algoInfo?.option_fields?.length) return false;
    const defaults = algoInfo.default_options || {};
    return algoInfo.option_fields.some((f) => {
      const currVal = stage.options[f.name] ?? f.default;
      const defVal = defaults[f.name] ?? f.default;
      return String(currVal) !== String(defVal);
    });
  }, []);

  const scrollToStageCard = useCallback((origIdx: number) => {
    const el = document.getElementById(`crypto-stage-card-${origIdx}`);
    if (!el) return;
    if (lenisRef.current?.scrollTo) {
      const rect = el.getBoundingClientRect();
      lenisRef.current.scrollTo(window.scrollY + rect.top - 92, { duration: 0.7 });
    } else {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, []);

  const renderStageOptionsPanel = (
    stage: StageItem,
    stageIdx: number,
    algoInfo: AlgorithmInfo
  ) => {
    const fields = algoInfo.option_fields || [];
    if (!fields.length) return null;

    const isModified = isStageOptionsModified(stage, algoInfo);

    const visibleFields = fields.filter((f) => {
      if (
        algoInfo.id === 'playfair' &&
        (f.name === 'replace_from' || f.name === 'replace_to') &&
        String(stage.options.grid_mode || '5x5') === '6x6'
      ) {
        return false;
      }
      if (
        (algoInfo.id === 'block_transposition' || algoInfo.id === 'columnar_transposition') &&
        f.name === 'pad_char' &&
        String(stage.options.pad_mode || 'pad') === 'none'
      ) {
        return false;
      }
      if (
        algoInfo.id === 'rot13' &&
        f.name === 'alphabet' &&
        String(stage.options.variant || 'rot13') !== 'custom' &&
        String(stage.options.alphabet ?? DEFAULT_ALPHABET) === DEFAULT_ALPHABET
      ) {
        return false;
      }
      return true;
    });

    const caseStrategy = String(stage.options.case_strategy || 'maintain');
    const currentAlphaRaw =
      stage.options.alphabet !== undefined ? String(stage.options.alphabet) : DEFAULT_ALPHABET;
    const normAlpha = normalizeUniqueAlphabet(currentAlphaRaw, caseStrategy);

    const affineCoprimes: number[] = [];
    if (algoInfo.id === 'affine' && normAlpha.length >= 2) {
      for (let n = 1; n < Math.min(normAlpha.length, 36); n += 1) {
        if (gcdInt(n, normAlpha.length) === 1 && (n !== 1 || normAlpha.length <= 2)) {
          affineCoprimes.push(n);
        }
      }
    }

    return (
      <div className="crypto-pop bg-[#0C0A12] border border-[#9E7EB5]/25 rounded-xl p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.07em] text-[#C4A4DA]">
            Parameter Kustom Algoritma
          </span>
          {isModified && (
            <button
              type="button"
              onClick={() => resetStageOptions(stageIdx)}
              className="crypto-focus min-h-[44px] px-2.5 inline-flex items-center font-mono text-[11px] text-[#ABA0B8] hover:text-[#F7F2FC] underline underline-offset-2"
            >
              Reset Default
            </button>
          )}
        </div>

        {algoInfo.id === 'affine' && affineCoprimes.length > 0 && (
          <div className="space-y-1.5">
            <div className="font-mono text-[11px] text-[#ABA0B8]">
              Nilai Slope <strong className="text-[#C4A4DA]">a</strong> valid untuk M={normAlpha.length}:
            </div>
            <div className="flex flex-wrap gap-1.5">
              {affineCoprimes.slice(0, 12).map((cp) => {
                const parts = stage.key.trim().split(/[\s,;]+/).filter(Boolean);
                const currB = parts.length >= 2 && /^[+-]?\d+$/.test(parts[1]) ? parts[1] : '8';
                const activeA = parts.length >= 1 && parseInt(parts[0], 10) === cp;
                return (
                  <button
                    key={`aff-cp-${cp}`}
                    type="button"
                    onClick={() => updateStageKey(stageIdx, `${cp},${currB}`)}
                    className={`crypto-focus font-mono text-[11px] min-h-[44px] px-3 rounded-lg border transition-colors ${
                      activeA
                        ? 'bg-[#4C2365] border-[#C4A4DA]/50 text-[#F7F2FC] font-semibold'
                        : 'bg-[#09080D] border-[#9E7EB5]/20 text-[#ABA0B8] hover:text-[#F7F2FC] hover:border-[#C4A4DA]/40'
                    }`}
                  >
                    a={cp}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {visibleFields.map((field) => {
            const fieldId = `opt-${stage.uid}-${field.name}`;
            const labelId = `opt-lbl-${stage.uid}-${field.name}`;
            const rawVal = stage.options[field.name] ?? field.default;

            if (field.type === 'alphabet') {
              const strVal = String(rawVal);
              const uniquePreview = normalizeUniqueAlphabet(strVal, caseStrategy);
              return (
                <div key={field.name} className="sm:col-span-2 lg:col-span-3 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <label htmlFor={fieldId} className="text-[11.5px] font-semibold text-[#F7F2FC]">
                      {field.label}
                    </label>
                    <span
                      className={`font-mono text-[11px] ${
                        uniquePreview.length < 2 ? 'text-[#FDA4AF]' : 'text-[#C4A4DA]'
                      }`}
                    >
                      {uniquePreview.length} simbol unik
                    </span>
                  </div>

                  <input
                    id={fieldId}
                    type="text"
                    value={strVal}
                    onChange={(e) => updateStageOption(stageIdx, field.name, e.target.value)}
                    placeholder={field.placeholder || DEFAULT_ALPHABET}
                    spellCheck={false}
                    className="crypto-focus w-full min-h-[44px] bg-[#09080D] border border-[#9E7EB5]/25 hover:border-[#C4A4DA]/40 rounded-lg px-3 text-xs font-mono text-[#F7F2FC] placeholder-[#ABA0B8]/65"
                  />

                  <div className="flex flex-wrap items-center gap-1.5">
                    {alphabetPresets.map((preset) => {
                      const isPresetActive = strVal === preset.value;
                      return (
                        <button
                          key={preset.id}
                          type="button"
                          onClick={() => {
                            updateStageOption(stageIdx, field.name, preset.value);
                            if (preset.id === 'base64' || preset.id === 'ascii95') {
                              updateStageOption(stageIdx, 'case_strategy', 'strict');
                            }
                          }}
                          className={`crypto-focus font-mono text-[11px] min-h-[44px] px-3 rounded-lg border transition-colors ${
                            isPresetActive
                              ? 'bg-[#4C2365]/80 border-[#C4A4DA]/50 text-[#F7F2FC] font-semibold'
                              : 'bg-[#15121C] border-[#9E7EB5]/20 text-[#ABA0B8] hover:text-[#F7F2FC] hover:border-[#C4A4DA]/35'
                          }`}
                        >
                          {preset.label}
                        </button>
                      );
                    })}
                    <button
                      type="button"
                      onClick={() => {
                        const base = normalizeUniqueAlphabet(strVal, caseStrategy);
                        const completed = normalizeUniqueAlphabet(
                          base + DEFAULT_ALPHABET,
                          caseStrategy
                        );
                        updateStageOption(stageIdx, field.name, completed);
                      }}
                      className="crypto-focus font-mono text-[11px] min-h-[44px] px-3 rounded-lg bg-[#15121C] border border-[#C4A4DA]/30 text-[#C4A4DA] hover:bg-[#4C2365]/45 hover:text-[#F7F2FC] transition-colors"
                    >
                      + Lengkapi a-z
                    </button>
                  </div>
                </div>
              );
            }

            if (field.type === 'select' && field.choices) {
              const selectOpts: SelectOptionItem[] = field.choices.map((ch) => ({
                value: ch.value,
                label: ch.label,
              }));
              return (
                <div key={field.name} className="space-y-1">
                  <label
                    id={labelId}
                    htmlFor={fieldId}
                    className="block text-[11.5px] font-semibold text-[#ABA0B8]"
                  >
                    {field.label}
                  </label>
                  <AmethystSelect
                    id={fieldId}
                    labelId={labelId}
                    value={String(rawVal)}
                    placeholder={field.label}
                    options={selectOpts}
                    onChange={(v) => updateStageOption(stageIdx, field.name, v)}
                    compact
                  />
                </div>
              );
            }

            if (field.type === 'number') {
              const numVal = Number(rawVal) || 0;
              const minVal = field.min ?? 0;
              const maxVal = field.max ?? 999;
              return (
                <div key={field.name} className="space-y-1">
                  <label
                    htmlFor={fieldId}
                    className="block text-[11.5px] font-semibold text-[#ABA0B8]"
                  >
                    {field.label}
                  </label>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        updateStageOption(stageIdx, field.name, Math.max(minVal, numVal - 1))
                      }
                      aria-label={`Kurangi ${field.label}`}
                      className="crypto-focus crypto-btn min-h-[44px] min-w-[44px] rounded-lg bg-[#09080D] border border-[#9E7EB5]/25 font-mono text-sm font-bold text-[#C4A4DA] hover:border-[#C4A4DA]/50"
                    >
                      -
                    </button>
                    <input
                      id={fieldId}
                      type="number"
                      min={minVal}
                      max={maxVal}
                      value={numVal}
                      onChange={(e) =>
                        updateStageOption(
                          stageIdx,
                          field.name,
                          Math.max(minVal, Math.min(maxVal, parseInt(e.target.value || '0', 10) || 0))
                        )
                      }
                      className="crypto-focus w-full min-h-[44px] bg-[#09080D] border border-[#9E7EB5]/25 rounded-lg px-3 text-center text-xs font-mono text-[#F7F2FC]"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        updateStageOption(stageIdx, field.name, Math.min(maxVal, numVal + 1))
                      }
                      aria-label={`Tambah ${field.label}`}
                      className="crypto-focus crypto-btn min-h-[44px] min-w-[44px] rounded-lg bg-[#09080D] border border-[#9E7EB5]/25 font-mono text-sm font-bold text-[#C4A4DA] hover:border-[#C4A4DA]/50"
                    >
                      +
                    </button>
                  </div>
                </div>
              );
            }

            if (field.type === 'short_text') {
              return (
                <div key={field.name} className="space-y-1">
                  <label
                    htmlFor={fieldId}
                    className="block text-[11.5px] font-semibold text-[#ABA0B8]"
                  >
                    {field.label}
                  </label>
                  <input
                    id={fieldId}
                    type="text"
                    maxLength={field.max_length || 2}
                    value={String(rawVal)}
                    onChange={(e) => updateStageOption(stageIdx, field.name, e.target.value)}
                    spellCheck={false}
                    className="crypto-focus w-full min-h-[44px] bg-[#09080D] border border-[#9E7EB5]/25 hover:border-[#C4A4DA]/40 rounded-lg px-3 text-xs font-mono text-[#F7F2FC]"
                  />
                </div>
              );
            }

            return (
              <div key={field.name} className="sm:col-span-2 lg:col-span-3 space-y-1">
                <label
                  htmlFor={fieldId}
                  className="block text-[11.5px] font-semibold text-[#ABA0B8]"
                >
                  {field.label}
                </label>
                <input
                  id={fieldId}
                  type="text"
                  value={String(rawVal)}
                  onChange={(e) => updateStageOption(stageIdx, field.name, e.target.value)}
                  placeholder={field.placeholder || ''}
                  spellCheck={false}
                  className="crypto-focus w-full min-h-[44px] bg-[#09080D] border border-[#9E7EB5]/25 hover:border-[#C4A4DA]/40 rounded-lg px-3 text-xs font-mono text-[#F7F2FC] placeholder-[#ABA0B8]/65"
                />
              </div>
            );
          })}
        </div>
      </div>
    );
  };

  const orderedExecutedStages = useMemo(() => {
    const entries = Object.entries(stageTraceMap).map(([idxStr, tr]) => ({
      origIdx: Number(idxStr),
      trace: tr,
    }));
    entries.sort((a, b) => a.trace.execStep - b.trace.execStep);
    return entries;
  }, [stageTraceMap]);

  return (
    <div
      className="crypto-shell min-h-dvh w-full bg-[#08060C] text-[#F7F2FC] flex flex-col selection:bg-[#9E7EB5]/35 selection:text-white"
      style={{ fontFamily: "'Plus Jakarta Sans', system-ui, sans-serif" }}
    >
      <style>{`
        .crypto-shell {
          background-image:
            radial-gradient(900px 520px at 50% -120px, rgba(76, 35, 101, 0.42), transparent 70%),
            radial-gradient(460px 280px at 88% 100%, rgba(127, 93, 153, 0.12), transparent 70%);
        }
        .crypto-focus:focus-visible {
          outline: 2px solid #C4A4DA !important;
          outline-offset: 2px !important;
        }
        @keyframes cryptoRevealUp {
          from {
            opacity: 0;
            transform: translateY(18px) scale(0.988);
          }
          to {
            opacity: 1;
            transform: translateY(0) scale(1);
          }
        }
        @keyframes cryptoSelectPop {
          from {
            opacity: 0;
            transform: translateY(-6px) scale(0.982);
          }
          to {
            opacity: 1;
            transform: translateY(0) scale(1);
          }
        }
        @keyframes cryptoOptIn {
          from {
            opacity: 0;
            transform: translateY(6px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }
        @keyframes cryptoWordUp {
          from {
            opacity: 0;
            transform: translateY(112%);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }
        @keyframes cryptoSwapPulse {
          0% {
            transform: scale(0.978);
          }
          60% {
            transform: scale(1.008);
          }
          100% {
            transform: none;
          }
        }
        .crypto-word-mask {
          display: inline-block;
          overflow: hidden;
          vertical-align: bottom;
          padding-bottom: 0.06em;
          margin-right: 0.24em;
        }
        .crypto-word-inner {
          display: inline-block;
          animation: cryptoWordUp 680ms cubic-bezier(0.22, 1, 0.36, 1) var(--word-delay, 0ms) both;
          will-change: transform, opacity;
        }
        .crypto-enter {
          animation: cryptoRevealUp 560ms cubic-bezier(0.22, 1, 0.36, 1) both;
        }
        .crypto-enter-d1 { animation-delay: 60ms; }
        .crypto-enter-d2 { animation-delay: 120ms; }
        .crypto-enter-d3 { animation-delay: 180ms; }
        .crypto-reveal-block {
          transition:
            transform 560ms cubic-bezier(0.22, 1, 0.36, 1),
            opacity 460ms ease;
        }
        .crypto-stage-card {
          position: relative;
          transition:
            transform 560ms cubic-bezier(0.22, 1, 0.36, 1),
            opacity 460ms ease,
            border-color 220ms ease,
            box-shadow 260ms cubic-bezier(0.22, 1, 0.36, 1);
          will-change: transform, opacity;
        }
        .crypto-stage-card.crypto-revealed {
          will-change: auto;
          transition:
            transform 240ms cubic-bezier(0.22, 1, 0.36, 1),
            opacity 320ms ease,
            border-color 220ms ease,
            box-shadow 260ms cubic-bezier(0.22, 1, 0.36, 1);
        }
        .crypto-scroll-hidden {
          opacity: 0;
          transform: translateY(28px) scale(0.965);
        }
        .crypto-scroll-visible {
          opacity: 1;
          transform: none;
        }
        .crypto-stage-card.crypto-revealed:hover {
          border-color: rgba(196, 164, 218, 0.34);
          box-shadow: 0 18px 38px -18px rgba(127, 93, 153, 0.56);
        }
        .crypto-stage-card:has([aria-haspopup="listbox"][aria-expanded="true"]) {
          z-index: 35;
          transform: none !important;
        }
        .crypto-preset-box:has([aria-haspopup="listbox"][aria-expanded="true"]) {
          position: relative;
          z-index: 40;
        }
        .crypto-stage-swapped {
          animation: cryptoSwapPulse 320ms cubic-bezier(0.22, 1, 0.36, 1);
        }
        .crypto-panel {
          transition:
            border-color 220ms ease,
            box-shadow 240ms cubic-bezier(0.22, 1, 0.36, 1);
        }
        .crypto-panel:has([aria-haspopup="listbox"][aria-expanded="true"]) {
          position: relative;
          z-index: 30;
        }
        .crypto-panel:hover {
          border-color: rgba(196, 164, 218, 0.28);
        }
        .crypto-pop {
          animation: cryptoSelectPop 190ms cubic-bezier(0.22, 1, 0.36, 1) both;
        }
        .crypto-opt-row {
          transition:
            background-color 140ms ease,
            border-color 140ms ease,
            transform 170ms cubic-bezier(0.22, 1, 0.36, 1),
            opacity 220ms ease;
        }
        .crypto-opt-stagger {
          animation: cryptoOptIn 220ms cubic-bezier(0.22, 1, 0.36, 1) var(--opt-stagger, 0ms) both;
        }
        .crypto-opt-scroll-hidden {
          opacity: 0;
          transform: translateY(8px);
        }
        .crypto-opt-scroll-visible {
          opacity: 1;
          transform: translateY(0);
        }
        .crypto-btn {
          transition:
            transform 160ms cubic-bezier(0.22, 1, 0.36, 1),
            background-color 160ms ease,
            border-color 160ms ease,
            box-shadow 180ms ease,
            color 160ms ease;
        }
        .crypto-btn:hover:not(:disabled) {
          transform: translateY(-1px);
        }
        .crypto-btn:active:not(:disabled) {
          transform: scale(0.97);
        }
        .crypto-scroll {
          overscroll-behavior: contain;
        }
      `}</style>

      <header className="ath-pub-nav">
        <div className="ath-pub-wrap ath-pub-nav-inner">
          <a href="/home" className="ath-pub-brand crypto-focus">
            <img src="/logo.png" alt="Athenaa" width={32} height={32} fetchPriority="high" />
            <span>Athenaa</span>
          </a>

          <nav className="ath-pub-links" aria-label="Navigasi Utama">
            <a href="/home" className="crypto-focus">
              Fitur Unggulan
            </a>
            <a href="/commands" className="crypto-focus">
              Commands
            </a>
            <a href="/console" className="crypto-focus">
              Web Console
            </a>
            <a href="/crypto" aria-current="page" className="active crypto-focus">
              Kripto
            </a>
          </nav>

          <div className="ath-pub-cta">
            <a href="/console" className="ath-pub-btn ath-pub-btn-ghost crypto-focus">
              Buka Console
            </a>
            <a
              href="/invite"
              target="_blank"
              rel="noopener noreferrer"
              className="ath-pub-btn ath-pub-btn-primary crypto-focus"
            >
              + Undang Bot
            </a>
          </div>
        </div>

        <nav className="ath-pub-wrap ath-pub-mobile-nav" aria-label="Navigasi Mobile">
          <a href="/home" className="crypto-focus">
            Fitur Unggulan
          </a>
          <a href="/commands" className="crypto-focus">
            Commands
          </a>
          <a href="/console" className="crypto-focus">
            Web Console
          </a>
          <a href="/crypto" aria-current="page" className="active crypto-focus">
            Kripto
          </a>
        </nav>
      </header>

      <main className="ath-pub-wrap flex-1 py-6 md:py-8 flex flex-col gap-5">
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-3 border-b border-[#9E7EB5]/20 pb-4">
          <div>
            <h1 className="font-display text-2xl md:text-[32px] font-extrabold tracking-tight text-[#F7F2FC] leading-tight">
              {['Laboratorium', 'Kriptografi', 'Multi-Tahap'].map((word, wIdx) => (
                <span key={word} className="crypto-word-mask">
                  <span
                    className="crypto-word-inner"
                    style={{ ['--word-delay' as string]: `${40 + wIdx * 65}ms` }}
                  >
                    {word}
                  </span>
                </span>
              ))}
            </h1>
            <p className="crypto-enter crypto-enter-d1 text-sm text-[#ABA0B8] mt-1.5">
              Ketik teks di kiri untuk melihat hasil enkripsi atau dekripsi secara real-time di kanan, lengkap dengan visualisasi interaktif tiap algoritma di bawah.
            </p>
          </div>
          {config && (
            <div className="crypto-enter crypto-enter-d1 font-mono text-xs text-[#ABA0B8] bg-[#100E15] border border-[#9E7EB5]/20 rounded-lg px-3 py-2 shrink-0">
              {config.algorithms.length} Algoritma · {stages.length} Tahap · Real-Time
            </div>
          )}
        </div>

        {loadingConfig && (
          <section
            className="crypto-enter bg-[#100E15] border border-[#9E7EB5]/20 rounded-xl p-8 text-center space-y-2"
            aria-live="polite"
          >
            <p className="font-display text-base font-semibold text-[#F7F2FC]">
              Memuat konfigurasi algoritma kriptografi...
            </p>
            <p className="text-sm text-[#ABA0B8]">
              Menyiapkan daftar cipher klasik, modern, visualisasi interaktif, dan preset pipeline.
            </p>
          </section>
        )}

        {!loadingConfig && configError && (
          <section
            role="alert"
            className="crypto-enter bg-[#100E15] border border-[#FDA4AF]/40 rounded-xl p-6 space-y-4"
          >
            <div className="space-y-1">
              <h2 className="font-display text-lg font-bold text-[#FDA4AF]">
                Konfigurasi Gagal Dimuat
              </h2>
              <p className="text-sm text-[#F7F2FC]">{configError}</p>
            </div>
            <button
              type="button"
              onClick={loadConfig}
              className="crypto-focus crypto-btn min-h-[44px] px-4 rounded-lg bg-[#C4A4DA] text-[#12081A] text-sm font-bold hover:bg-[#D5BBE7]"
            >
              Muat Ulang Konfigurasi
            </button>
          </section>
        )}

        {!loadingConfig && config && (
          <div className="flex flex-col gap-5">
            {/* Top Row: Left = Input, Right = Real-Time Output */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
              <section
                className="crypto-enter crypto-enter-d1 crypto-panel bg-[#100E15] border border-[#9E7EB5]/20 rounded-xl p-4 sm:p-5 flex flex-col gap-3.5"
                aria-labelledby="col-input-heading"
              >
                <div className="flex flex-wrap items-center justify-between gap-2.5">
                  <div>
                    <h2
                      id="col-input-heading"
                      className="font-display text-base font-bold text-[#F7F2FC]"
                    >
                      Data Input
                    </h2>
                    <p className="font-mono text-[11.5px] text-[#ABA0B8] mt-0.5">
                      {mode === 'encrypt'
                        ? 'Mode Enkripsi: Plaintext -> Ciphertext'
                        : 'Mode Dekripsi: Ciphertext -> Plaintext'}
                    </p>
                  </div>

                  <div
                    className="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-[#09080D] border border-[#9E7EB5]/20"
                    role="group"
                    aria-label="Pilih mode pemrosesan"
                  >
                    <button
                      type="button"
                      aria-pressed={mode === 'encrypt'}
                      onClick={() => switchModeWithRsaSync('encrypt')}
                      className={`crypto-focus crypto-btn min-h-[44px] px-4 rounded-lg text-xs sm:text-sm font-semibold ${
                        mode === 'encrypt'
                          ? 'bg-[#C4A4DA] text-[#12081A] font-bold'
                          : 'text-[#ABA0B8] hover:text-[#F7F2FC] hover:bg-[#15121C]'
                      }`}
                    >
                      Encrypt
                    </button>
                    <button
                      type="button"
                      aria-pressed={mode === 'decrypt'}
                      onClick={() => switchModeWithRsaSync('decrypt')}
                      className={`crypto-focus crypto-btn min-h-[44px] px-4 rounded-lg text-xs sm:text-sm font-semibold ${
                        mode === 'decrypt'
                          ? 'bg-[#C4A4DA] text-[#12081A] font-bold'
                          : 'text-[#ABA0B8] hover:text-[#F7F2FC] hover:bg-[#15121C]'
                      }`}
                    >
                      Decrypt
                    </button>
                  </div>
                </div>

                <div className="flex-1 flex flex-col gap-2">
                  <div className="flex items-center justify-between gap-2">
                    <label
                      htmlFor="crypto-input-text"
                      className="text-xs font-semibold text-[#F7F2FC]"
                    >
                      {mode === 'encrypt' ? 'Teks Asli (Plaintext)' : 'Teks Sandi (Ciphertext)'}
                    </label>
                    <span
                      className={`font-mono text-xs ${
                        rsaByteExceeded ? 'text-[#FDA4AF] font-semibold' : 'text-[#ABA0B8]'
                      }`}
                    >
                      {inputBytes} byte{firstStageIsRsaEncrypt ? ` / ${rsaMaxBytes} maks` : ''}
                    </span>
                  </div>

                  <textarea
                    id="crypto-input-text"
                    data-lenis-prevent
                    value={inputText}
                    onChange={(e) => setInputText(e.target.value)}
                    aria-invalid={rsaByteExceeded}
                    aria-describedby={rsaByteExceeded ? 'rsa-byte-limit-msg' : undefined}
                    placeholder={
                      mode === 'encrypt'
                        ? 'Ketik plaintext di sini, output di kanan akan muncul secara langsung...'
                        : 'Tempel ciphertext di sini untuk didekripsi secara langsung...'
                    }
                    spellCheck={false}
                    rows={6}
                    className={`crypto-focus crypto-scroll w-full flex-1 min-h-[168px] bg-[#09080D] border rounded-xl p-3.5 text-sm font-mono text-[#F7F2FC] placeholder-[#ABA0B8]/65 resize-y transition-colors ${
                      rsaByteExceeded
                        ? 'border-[#FDA4AF]'
                        : 'border-[#9E7EB5]/25 hover:border-[#C4A4DA]/40'
                    }`}
                  />

                  {rsaByteExceeded && (
                    <p id="rsa-byte-limit-msg" className="text-xs text-[#FDA4AF] leading-relaxed">
                      Input saat ini {inputBytes} byte UTF-8. Enkripsi RSA-OAEP-2048 dengan hash aktif membatasi input maksimal {rsaMaxBytes} byte.
                    </p>
                  )}

                  {!rsaByteExceeded && hasLaterRsaEncrypt && (
                    <p className="text-xs text-[#ABA0B8] leading-relaxed">
                      Pipeline memuat RSA-OAEP-2048 pada tahap lanjutan; pastikan hasil tahap sebelum RSA tidak melebihi batas byte OAEP.
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <span className="font-mono text-[11.5px] text-[#ABA0B8]" aria-live="polite">
                    {executing
                      ? 'Memperbarui hasil & visualisasi...'
                      : 'Real-time aktif: hasil diperbarui otomatis'}
                  </span>

                  <button
                    type="button"
                    disabled={!inputText}
                    onClick={() => {
                      setInputText('');
                      setError(null);
                      setErrorStageIndex(null);
                    }}
                    className="crypto-focus crypto-btn min-h-[44px] px-3.5 rounded-xl bg-[#15121C] border border-[#9E7EB5]/20 text-xs font-semibold text-[#ABA0B8] hover:text-[#F7F2FC] hover:border-[#C4A4DA]/35 disabled:opacity-40"
                  >
                    Bersihkan Input
                  </button>
                </div>
              </section>

              <section
                className="crypto-enter crypto-enter-d2 crypto-panel bg-[#100E15] border border-[#9E7EB5]/20 rounded-xl p-4 sm:p-5 flex flex-col gap-3.5"
                aria-labelledby="col-result-heading"
              >
                <div className="flex flex-wrap items-center justify-between gap-2.5">
                  <div>
                    <h2
                      id="col-result-heading"
                      className="font-display text-base font-bold text-[#F7F2FC]"
                    >
                      Output Akhir
                    </h2>
                    <p className="font-mono text-[11.5px] text-[#ABA0B8] mt-0.5">
                      {mode === 'encrypt'
                        ? `Hasil akhir setelah ${stages.length} tahap enkripsi`
                        : `Hasil pemulihan setelah ${stages.length} tahap dekripsi`}
                    </p>
                  </div>

                  <div className="min-h-[44px] px-3 rounded-xl bg-[#09080D] border border-[#9E7EB5]/20 inline-flex items-center gap-2 font-mono text-xs">
                    <span className="text-[#C4A4DA] font-semibold">
                      {mode === 'encrypt' ? 'CIPHERTEXT' : 'PLAINTEXT'}
                    </span>
                    <span className="text-[#ABA0B8]">· {outputBytes} byte</span>
                  </div>
                </div>

                {error && (
                  <div
                    role="status"
                    aria-live="polite"
                    className="p-3 rounded-xl bg-[#3B101B] border border-[#FDA4AF]/45 text-xs text-[#F7F2FC] leading-relaxed"
                  >
                    <strong className="font-semibold text-[#FDA4AF]">Periksa Konfigurasi: </strong>
                    {error}
                  </div>
                )}

                {!error && waitingStatusMessage && (
                  <div
                    aria-live="polite"
                    className="px-3.5 py-2.5 rounded-xl bg-[#15121C] border border-[#9E7EB5]/20 flex flex-wrap items-center justify-between gap-2 text-xs text-[#ABA0B8]"
                  >
                    <span>{waitingStatusMessage}</span>
                    {hasEmptyRequiredKeys && (
                      <button
                        type="button"
                        onClick={generateAllMissingKeys}
                        disabled={generatingAll}
                        className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#4C2365] border border-[#C4A4DA]/40 font-semibold text-[#F7F2FC] hover:bg-[#5D2C7B]"
                      >
                        {generatingAll ? 'Mengacak...' : 'Acak Kunci Kosong'}
                      </button>
                    )}
                  </div>
                )}

                <div className="flex-1 flex flex-col gap-2">
                  <label
                    htmlFor="crypto-output-text"
                    className="text-xs font-semibold text-[#F7F2FC]"
                  >
                    {mode === 'encrypt' ? 'Output Ciphertext Akhir' : 'Output Plaintext Akhir'}
                  </label>
                  <textarea
                    id="crypto-output-text"
                    data-lenis-prevent
                    value={outputText}
                    readOnly
                    rows={6}
                    spellCheck={false}
                    placeholder={
                      waitingStatusMessage ||
                      (mode === 'encrypt'
                        ? 'Hasil enkripsi akhir akan tampil otomatis di sini...'
                        : 'Hasil dekripsi akhir akan tampil otomatis di sini...')
                    }
                    className="crypto-focus crypto-scroll w-full flex-1 min-h-[168px] bg-[#09080D] border border-[#9E7EB5]/25 rounded-xl p-3.5 text-sm font-mono text-[#F7F2FC] placeholder-[#ABA0B8]/65 resize-y"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                  <button
                    type="button"
                    onClick={() => markCopied('final-output', outputText)}
                    disabled={!outputText}
                    className="crypto-focus crypto-btn min-h-[44px] px-3.5 rounded-xl bg-[#15121C] border border-[#9E7EB5]/25 text-xs font-semibold text-[#F7F2FC] hover:border-[#C4A4DA]/45 disabled:opacity-40"
                  >
                    {copiedToken === 'final-output' ? 'Hasil Tersalin' : 'Copy Hasil'}
                  </button>
                  <button
                    type="button"
                    onClick={handleReverseTest}
                    disabled={!outputText}
                    className="crypto-focus crypto-btn min-h-[44px] px-3.5 rounded-xl bg-[#4C2365] border border-[#C4A4DA]/35 text-xs font-semibold text-[#F7F2FC] hover:bg-[#5D2C7B] disabled:opacity-40"
                  >
                    Balik Uji ({mode === 'encrypt' ? 'Ke Decrypt' : 'Ke Encrypt'})
                  </button>
                </div>
              </section>
            </div>

            {/* Bottom Full-Width Section: Algorithms, Keys, Collapsible > Advanced, & Interactive Visualizers */}
            <section
              className="crypto-enter crypto-enter-d3 crypto-panel bg-[#100E15] border border-[#9E7EB5]/20 rounded-xl p-4 sm:p-5 space-y-4"
              aria-labelledby="col-pipeline-heading"
            >
              <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-3 border-b border-[#9E7EB5]/18 pb-4">
                <div>
                  <h2
                    id="col-pipeline-heading"
                    className="font-display text-lg font-bold text-[#F7F2FC]"
                  >
                    Susunan Algoritma &amp; Visualisasi Tahapan
                  </h2>
                  <p className="font-mono text-xs text-[#ABA0B8] mt-0.5">
                    {mode === 'encrypt'
                      ? `Alur eksekusi berantai: Tahap 1 -> Tahap ${stages.length}`
                      : `Alur dekripsi otomatis dibalik: Tahap ${stages.length} -> Tahap 1`}
                  </p>
                </div>

                <div className="flex flex-col sm:flex-row flex-wrap items-stretch sm:items-end gap-2.5">
                  <div className="crypto-preset-box w-full sm:w-[300px] space-y-1">
                    <label
                      id="crypto-preset-label"
                      htmlFor="crypto-preset-select"
                      className="block text-[11.5px] font-semibold text-[#ABA0B8]"
                    >
                      Pilih Preset Alur
                    </label>
                    <AmethystSelect
                      id="crypto-preset-select"
                      labelId="crypto-preset-label"
                      value={selectedPreset}
                      placeholder="Susun manual (tanpa preset)"
                      options={presetSelectOptions}
                      onChange={handlePresetChange}
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {hasEmptyRequiredKeys && (
                      <button
                        type="button"
                        onClick={generateAllMissingKeys}
                        disabled={generatingAll}
                        className="crypto-focus crypto-btn min-h-[44px] px-3.5 rounded-lg bg-[#15121C] border border-[#9E7EB5]/25 text-xs font-semibold text-[#C4A4DA] hover:bg-[#1C1826] hover:border-[#C4A4DA]/45 disabled:opacity-50"
                      >
                        {generatingAll ? 'Mengacak...' : 'Acak Kunci Kosong'}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={addStage}
                      className="crypto-focus crypto-btn min-h-[44px] px-4 rounded-lg bg-[#4C2365] border border-[#C4A4DA]/35 text-xs font-semibold text-[#F7F2FC] hover:bg-[#5D2C7B]"
                    >
                      + Tambah Tahap
                    </button>
                  </div>
                </div>
              </div>

              {stages.length > 1 && orderedExecutedStages.length > 0 && (
                <div
                  data-lenis-prevent
                  className="crypto-scroll flex items-center gap-2 overflow-x-auto pb-1"
                  aria-label="Ringkasan alur tahapan aktif"
                >
                  <span className="font-mono text-[11px] px-2.5 py-1.5 rounded-lg bg-[#09080D] border border-[#9E7EB5]/20 text-[#ABA0B8] shrink-0">
                    Input ({inputBytes} B)
                  </span>
                  {orderedExecutedStages.map(({ origIdx, trace }) => {
                    const label =
                      algoMap.get(stages[origIdx]?.algorithm || '')?.label ||
                      `Tahap ${origIdx + 1}`;
                    return (
                      <React.Fragment key={`crumb-${origIdx}`}>
                        <span className="font-mono text-xs text-[#ABA0B8] shrink-0">-&gt;</span>
                        <button
                          type="button"
                          onClick={() => scrollToStageCard(origIdx)}
                          className="crypto-focus min-h-[44px] px-3 rounded-lg bg-[#15121C] border border-[#C4A4DA]/30 hover:border-[#C4A4DA] font-mono text-[11.5px] text-[#F7F2FC] shrink-0 transition-colors"
                        >
                          <span className="text-[#C4A4DA] font-bold">
                            {String(origIdx + 1).padStart(2, '0')}
                          </span>{' '}
                          {label}{' '}
                          <span className="text-[#ABA0B8]">({trace.byteLength} B)</span>
                        </button>
                      </React.Fragment>
                    );
                  })}
                </div>
              )}

              <div className="space-y-4" role="list" aria-label="Daftar tahap kriptografi">
                {stages.map((stage, idx) => {
                  const algoInfo = stage.algorithm ? algoMap.get(stage.algorithm) || null : null;
                  const priorEncoded = getPriorEncodedProducer(idx);
                  const currentInvalid = isStageCurrentlyIncompatible(idx, stage);
                  const isErroredStage = errorStageIndex === idx;
                  const keyRequired = isStageKeyRequired(stage);
                  const caesarBadge =
                    algoInfo?.id === 'caesar' ? computeCaesarBadge(stage.key, stage.options) : null;
                  const hasCustomFields = Boolean(algoInfo?.option_fields?.length);
                  const isAdvancedOpen = Boolean(advancedOpenMap[stage.uid]);
                  const hasModifiedOpts = isStageOptionsModified(stage, algoInfo);

                  const selectId = `stage-algo-${stage.uid}`;
                  const selectLabelId = `stage-label-${stage.uid}`;
                  const keyInputId = `stage-key-${stage.uid}`;
                  const alreadyRevealed = revealedUidsRef.current.has(stage.uid);
                  const isSwapped = swappedUids.includes(stage.uid);

                  const stageTrace = stageTraceMap[idx];
                  const isEntryStage =
                    (mode === 'encrypt' && idx === 0) ||
                    (mode === 'decrypt' && idx === stages.length - 1);
                  const visualizerInput = stageTrace
                    ? stageTrace.input
                    : isEntryStage
                      ? inputText
                      : '';
                  const visualizerOutput = stageTrace ? stageTrace.output : '';

                  return (
                    <div
                      key={stage.uid}
                      id={`crypto-stage-card-${idx}`}
                      role="listitem"
                      data-scroll-reveal={stage.uid}
                      className={`crypto-stage-card ${
                        alreadyRevealed
                          ? 'crypto-scroll-visible crypto-revealed'
                          : 'crypto-scroll-hidden'
                      } ${isSwapped ? 'crypto-stage-swapped' : ''} bg-[#15121C] border rounded-xl p-4 sm:p-5 space-y-4 ${
                        currentInvalid || isErroredStage
                          ? 'border-[#FDA4AF]/60'
                          : 'border-[#9E7EB5]/20'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2.5">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <span className="inline-flex items-center justify-center px-2.5 py-1 rounded-md bg-[#4C2365] border border-[#C4A4DA]/45 font-mono text-xs font-bold text-[#F7F2FC]">
                            {String(idx + 1).padStart(2, '0')}
                          </span>
                          <span className="font-display text-base font-bold text-[#F7F2FC]">
                            {algoInfo ? algoInfo.label : `Tahap ${idx + 1}`}
                          </span>
                          {caesarBadge && (
                            <span className="font-mono text-[11px] px-2 py-0.5 rounded-md bg-[#09080D] border border-[#C4A4DA]/35 text-[#C4A4DA]">
                              {caesarBadge}
                            </span>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          {algoInfo && hasCustomFields && (
                            <button
                              type="button"
                              aria-expanded={isAdvancedOpen}
                              onClick={() => toggleAdvanced(stage.uid)}
                              className={`crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg border text-xs font-semibold inline-flex items-center gap-1.5 ${
                                isAdvancedOpen
                                  ? 'bg-[#4C2365]/65 border-[#C4A4DA]/60 text-[#F7F2FC]'
                                  : 'bg-[#09080D] border-[#9E7EB5]/25 text-[#C4A4DA] hover:border-[#C4A4DA]/55 hover:text-[#F7F2FC]'
                              }`}
                            >
                              <svg
                                width="13"
                                height="13"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth="2.4"
                                strokeLinecap="round"
                                strokeLinejoin="round"
                                aria-hidden="true"
                                className={`transition-transform duration-200 ${
                                  isAdvancedOpen ? 'rotate-90' : ''
                                }`}
                              >
                                <polyline points="9 18 15 12 9 6" />
                              </svg>
                              <span>Advanced</span>
                              {hasModifiedOpts && (
                                <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-[#C4A4DA] text-[#12081A] font-bold">
                                  Kustom
                                </span>
                              )}
                            </button>
                          )}

                          <button
                            type="button"
                            onClick={() => moveStage(idx, 'up')}
                            disabled={idx === 0}
                            aria-label={`Pindahkan Tahap ${idx + 1} ke atas`}
                            className="crypto-focus crypto-btn min-h-[44px] min-w-[44px] px-2.5 rounded-lg bg-[#09080D] border border-[#9E7EB5]/20 text-xs font-semibold text-[#ABA0B8] hover:text-[#F7F2FC] hover:border-[#C4A4DA]/40 disabled:opacity-35"
                          >
                            Naik
                          </button>
                          <button
                            type="button"
                            onClick={() => moveStage(idx, 'down')}
                            disabled={idx === stages.length - 1}
                            aria-label={`Pindahkan Tahap ${idx + 1} ke bawah`}
                            className="crypto-focus crypto-btn min-h-[44px] min-w-[44px] px-2.5 rounded-lg bg-[#09080D] border border-[#9E7EB5]/20 text-xs font-semibold text-[#ABA0B8] hover:text-[#F7F2FC] hover:border-[#C4A4DA]/40 disabled:opacity-35"
                          >
                            Turun
                          </button>
                          {stages.length > 1 && (
                            <button
                              type="button"
                              onClick={() => removeStage(idx)}
                              aria-label={`Hapus Tahap ${idx + 1}`}
                              className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#09080D] border border-[#9E7EB5]/20 text-xs font-semibold text-[#ABA0B8] hover:text-[#FDA4AF] hover:border-[#FDA4AF]/45"
                            >
                              Hapus
                            </button>
                          )}
                        </div>
                      </div>

                      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3.5 items-start">
                        <div className="lg:col-span-5 space-y-1.5">
                          <label
                            id={selectLabelId}
                            htmlFor={selectId}
                            className="block text-xs font-semibold text-[#F7F2FC]"
                          >
                            Algoritma Tahap {idx + 1}
                          </label>
                          <AmethystSelect
                            id={selectId}
                            labelId={selectLabelId}
                            value={stage.algorithm}
                            placeholder={`Pilih algoritma untuk Tahap ${idx + 1}`}
                            options={buildStageOptions(idx)}
                            onChange={(val) => updateStageAlgorithm(idx, val)}
                          />
                          {algoInfo && (
                            <p className="text-[11.5px] text-[#ABA0B8] leading-relaxed">
                              {algoInfo.description}
                            </p>
                          )}
                        </div>

                        <div className="lg:col-span-7">
                          {!algoInfo ? (
                            <div className="min-h-[44px] mt-0 lg:mt-[22px] bg-[#09080D] border border-[#9E7EB5]/18 rounded-lg px-3.5 py-3 text-xs text-[#ABA0B8]">
                              Pilih salah satu dari 18 algoritma di sebelah kiri untuk membuka pengaturan kunci dan visualisasi interaktif tahap ini.
                            </div>
                          ) : !keyRequired ? (
                            <div className="space-y-1.5">
                              <span className="block text-xs font-semibold text-[#F7F2FC]">
                                Kunci {algoInfo.label}
                              </span>
                              <div className="min-h-[44px] flex items-center bg-[#09080D] border border-[#9E7EB5]/20 rounded-lg px-3.5 py-2.5 font-mono text-xs text-[#C4A4DA]">
                                {algoInfo.id === 'vigenere' &&
                                String(stage.options.variant) === 'trithemius'
                                  ? 'Mode Trithemius memakai pergeseran progresif otomatis (0, 1, 2, ...) tanpa kunci.'
                                  : algoInfo.key_hint}
                              </div>
                            </div>
                          ) : (
                            <div className="space-y-1.5">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <label
                                  htmlFor={keyInputId}
                                  className="text-xs font-semibold text-[#F7F2FC]"
                                >
                                  {algoInfo.id === 'caesar'
                                    ? 'Shift / Kunci Caesar'
                                    : `Kunci ${algoInfo.label}`}
                                </label>

                                <div className="flex flex-wrap items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => generateKeyForStage(idx)}
                                    disabled={generatingStageUid === stage.uid}
                                    className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#09080D] border border-[#9E7EB5]/25 text-xs font-semibold text-[#C4A4DA] hover:border-[#C4A4DA]/50 hover:bg-[#100E15] disabled:opacity-50"
                                  >
                                    {generatingStageUid === stage.uid
                                      ? 'Membuat...'
                                      : 'Generate Key'}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => markCopied(`key-${stage.uid}`, stage.key)}
                                    disabled={!stage.key}
                                    className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#09080D] border border-[#9E7EB5]/25 text-xs font-semibold text-[#ABA0B8] hover:text-[#F7F2FC] hover:border-[#C4A4DA]/45 disabled:opacity-40"
                                  >
                                    {copiedToken === `key-${stage.uid}` ? 'Tersalin' : 'Copy Key'}
                                  </button>
                                </div>
                              </div>

                              {algoInfo.multiline_key ? (
                                <textarea
                                  id={keyInputId}
                                  data-lenis-prevent
                                  value={stage.key}
                                  onChange={(e) => updateStageKey(idx, e.target.value)}
                                  placeholder={algoInfo.key_placeholder}
                                  rows={algoInfo.id === 'rsa_oaep' ? 4 : 3}
                                  spellCheck={false}
                                  className="crypto-focus crypto-scroll w-full bg-[#09080D] border border-[#9E7EB5]/25 hover:border-[#C4A4DA]/40 rounded-lg p-3 text-xs font-mono text-[#F7F2FC] placeholder-[#ABA0B8]/70 resize-y transition-colors"
                                />
                              ) : algoInfo.id === 'caesar' ? (
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => stepCaesarShift(idx, -1)}
                                    aria-label="Kurangi nilai shift Caesar"
                                    className="crypto-focus crypto-btn min-h-[44px] min-w-[44px] rounded-lg bg-[#09080D] border border-[#9E7EB5]/25 font-mono text-base font-bold text-[#C4A4DA] hover:border-[#C4A4DA]/50 hover:bg-[#100E15]"
                                  >
                                    -
                                  </button>
                                  <input
                                    id={keyInputId}
                                    type="text"
                                    value={stage.key}
                                    onChange={(e) => updateStageKey(idx, e.target.value)}
                                    placeholder={algoInfo.key_placeholder}
                                    spellCheck={false}
                                    className="crypto-focus w-full min-h-[44px] bg-[#09080D] border border-[#9E7EB5]/25 hover:border-[#C4A4DA]/40 rounded-lg px-3 text-sm font-mono text-[#F7F2FC] placeholder-[#ABA0B8]/70 transition-colors"
                                  />
                                  <button
                                    type="button"
                                    onClick={() => stepCaesarShift(idx, 1)}
                                    aria-label="Tambah nilai shift Caesar"
                                    className="crypto-focus crypto-btn min-h-[44px] min-w-[44px] rounded-lg bg-[#09080D] border border-[#9E7EB5]/25 font-mono text-base font-bold text-[#C4A4DA] hover:border-[#C4A4DA]/50 hover:bg-[#100E15]"
                                  >
                                    +
                                  </button>
                                </div>
                              ) : (
                                <input
                                  id={keyInputId}
                                  type="text"
                                  value={stage.key}
                                  onChange={(e) => updateStageKey(idx, e.target.value)}
                                  placeholder={algoInfo.key_placeholder}
                                  spellCheck={false}
                                  className="crypto-focus w-full min-h-[44px] bg-[#09080D] border border-[#9E7EB5]/25 hover:border-[#C4A4DA]/40 rounded-lg px-3 text-sm font-mono text-[#F7F2FC] placeholder-[#ABA0B8]/70 transition-colors"
                                />
                              )}

                              <p className="text-[11.5px] text-[#ABA0B8]">{algoInfo.key_hint}</p>

                              {algoInfo.id === 'rsa_oaep' && stage.rsaPair && (
                                <div className="bg-[#09080D] border border-[#9E7EB5]/20 rounded-lg p-3 space-y-2">
                                  <div className="font-mono text-[11px] text-[#C4A4DA]">
                                    Pasangan kunci RSA-2048 tersimpan di sesi ini (otomatis berganti saat Balik Uji):
                                  </div>
                                  <div className="flex flex-wrap gap-2">
                                    <button
                                      type="button"
                                      onClick={() => updateStageKey(idx, stage.rsaPair!.public_key)}
                                      className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#15121C] border border-[#9E7EB5]/25 text-xs font-semibold text-[#F7F2FC] hover:border-[#C4A4DA]/45"
                                    >
                                      Pakai Public Key
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => updateStageKey(idx, stage.rsaPair!.private_key)}
                                      className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#15121C] border border-[#9E7EB5]/25 text-xs font-semibold text-[#F7F2FC] hover:border-[#C4A4DA]/45"
                                    >
                                      Pakai Private Key
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() =>
                                        markCopied(
                                          `rsa-priv-${stage.uid}`,
                                          stage.rsaPair!.private_key
                                        )
                                      }
                                      className="crypto-focus crypto-btn min-h-[44px] px-3 rounded-lg bg-[#15121C] border border-[#9E7EB5]/25 text-xs font-semibold text-[#ABA0B8] hover:text-[#F7F2FC]"
                                    >
                                      {copiedToken === `rsa-priv-${stage.uid}`
                                        ? 'Private Tersalin'
                                        : 'Salin Private Key'}
                                    </button>
                                  </div>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      </div>

                      {priorEncoded && currentInvalid && algoInfo && (
                        <div className="bg-[#24101C] border border-[#FDA4AF]/45 rounded-xl p-3 space-y-2">
                          <p className="text-xs text-[#FDA4AF] leading-relaxed">
                            Tahap sebelumnya ({priorEncoded.info.label}) menghasilkan output{' '}
                            <strong>{priorEncoded.encoding.toUpperCase()}</strong> yang memuat angka atau simbol di luar alfabet klasik default.
                          </p>
                          {algoInfo.id !== 'playfair' && algoInfo.id !== 'hill' && (
                            <button
                              type="button"
                              onClick={() =>
                                autoAdaptStageForEncodedInput(idx, priorEncoded.encoding)
                              }
                              className="crypto-focus crypto-btn min-h-[44px] px-3.5 rounded-lg bg-[#4C2365] border border-[#C4A4DA]/45 text-xs font-semibold text-[#F7F2FC] hover:bg-[#5D2C7B]"
                            >
                              {algoInfo.id === 'block_transposition' ||
                              algoInfo.id === 'columnar_transposition'
                                ? 'Aktifkan Mode Tanpa Padding Otomatis'
                                : `Sesuaikan Alphabet ke ${priorEncoded.encoding.toUpperCase()} Otomatis`}
                            </button>
                          )}
                        </div>
                      )}

                      {algoInfo && isAdvancedOpen && renderStageOptionsPanel(stage, idx, algoInfo)}

                      {algoInfo && (
                        <CryptoVisualizer
                          algorithm={algoInfo.id}
                          algoLabel={algoInfo.label}
                          mode={mode}
                          stageKey={stage.key}
                          options={stage.options}
                          stageInput={visualizerInput}
                          stageOutput={visualizerOutput}
                          hasTrace={Boolean(stageTrace)}
                          onUpdateOption={(optName, optVal) =>
                            updateStageOption(idx, optName, optVal)
                          }
                        />
                      )}
                    </div>
                  );
                })}
                <div ref={stagesEndRef} />
              </div>
            </section>
          </div>
        )}
      </main>

      <footer
        data-scroll-reveal="crypto-footer"
        className={`crypto-reveal-block ${
          revealedUidsRef.current.has('crypto-footer')
            ? 'crypto-scroll-visible crypto-revealed'
            : 'crypto-scroll-hidden'
        } border-t border-[#9E7EB5]/20 py-5 mt-4`}
      >
        <div className="ath-pub-wrap flex flex-wrap items-center justify-between gap-3 text-xs text-[#ABA0B8]">
          <span>&copy; 2026 Athenaa Studio Console · Obsidian Amethyst v1.6</span>
          <div className="flex items-center gap-4">
            <a href="/home" className="crypto-focus hover:text-[#F7F2FC] transition-colors">
              Beranda
            </a>
            <a href="/commands" className="crypto-focus hover:text-[#F7F2FC] transition-colors">
              Commands
            </a>
            <a href="/console" className="crypto-focus hover:text-[#F7F2FC] transition-colors">
              Web Console
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
