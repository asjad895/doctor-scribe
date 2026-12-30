// Scalable client-side evidence search & multi-token transcript highlighter.

let SYNONYMS = {
  "1": ["ek", "one"],
  "2": ["do", "two"],
  "3": ["teen", "tin", "three"],
  "4": ["chaar", "char", "four"],
  "5": ["paanch", "panch", "five"],
  "6": ["chhe", "che", "six"],
  "7": ["saat", "sat", "seven"],
  "8": ["aath", "ath", "eight"],
  "9": ["nau", "nine"],
  "10": ["das", "ten"],
  day: ["days", "din"],
  days: ["day", "din"],
  week: ["weeks", "wk", "hafta", "hafte"],
  month: ["months", "mo", "mahina", "mahine"],
  male: ["m", "boy", "ladka", "purush", "man"],
  female: ["f", "girl", "ladki", "mahila", "woman"],
  year: ["years", "yr", "yrs", "saal"],
  years: ["year", "yr", "yrs", "saal"],
  weight: ["wt", "wajan", "kg"],
  temp: ["temperature", "bukhar", "fever"],
};

export function setEvidenceSynonyms(remoteMap) {
  if (remoteMap && typeof remoteMap === "object") {
    SYNONYMS = { ...SYNONYMS, ...remoteMap };
  }
}

export function formatSec(sec) {
  if (sec === null || sec === undefined || Number.isNaN(Number(sec))) return "";
  const total = Math.max(0, Math.floor(Number(sec)));
  const mm = String(Math.floor(total / 60)).padStart(2, "0");
  const ss = String(total % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

export function getTurnTimes(turn) {
  const startRaw = turn?.metadata?.start_sec ?? turn?.start_sec ?? null;
  const endRaw = turn?.metadata?.end_sec ?? turn?.end_sec ?? null;
  const startSec = startRaw !== null && startRaw !== undefined ? Number(startRaw) : null;
  const endSec = endRaw !== null && endRaw !== undefined ? Number(endRaw) : null;
  let label = turn?.timestamp ? String(turn.timestamp) : "";
  if (!label && startSec !== null && !Number.isNaN(startSec)) {
    const s = formatSec(startSec);
    const e = endSec !== null && !Number.isNaN(endSec) && endSec > startSec ? formatSec(endSec) : "";
    label = e ? `${s}–${e}` : s;
  }
  return { startSec, endSec, label };
}

function normalizeText(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s./]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function expandSearchTokens(query) {
  const raw = String(query || "").toLowerCase().match(/[\p{L}\p{N}./]+/gu) || [];
  const out = [];
  for (let tok of raw) {
    if (/^\d+\.0+$/.test(tok)) tok = tok.split(".")[0];
    if (!tok) continue;
    out.push(tok);
    if (SYNONYMS[tok]) out.push(...SYNONYMS[tok]);
  }
  return Array.from(new Set(out));
}

export function findMatchedTurnIndex(turns, target, speakerRoles = {}) {
  if (!target || (!target.quote && target.turnIndex === undefined && target.startSec === null && target.startSec === undefined)) {
    return -1;
  }
  if (typeof target.turnIndex === "number" && target.turnIndex >= 0 && target.turnIndex < (turns || []).length) {
    return target.turnIndex;
  }

  const normQuote = normalizeText(target.quote);
  const tokens = expandSearchTokens(target.quote);
  const rawNums = (String(target.quote || "").toLowerCase().match(/[\p{L}\p{N}./]+/gu) || [])
    .map((t) => (/^\d+\.0+$/.test(t) ? t.split(".")[0] : t))
    .filter((t) => /\d/.test(t));
  let bestIdx = -1;
  let bestScore = 0;

  (turns || []).forEach((t, idx) => {
    let score = 0;
    const rawText = String(t.text || "");
    const normText = normalizeText(rawText);
    const textWords = new Set(
      (rawText.toLowerCase().match(/[\p{L}\p{N}./]+/gu) || []).map((w) => (/^\d+\.0+$/.test(w) ? w.split(".")[0] : w))
    );
    const { startSec, endSec } = getTurnTimes(t);

    if (normQuote && (normText.includes(normQuote) || (normText.length >= 8 && normQuote.includes(normText)))) {
      score += 120;
    } else if (tokens.length > 0) {
      const hits = tokens.filter((tok) => textWords.has(tok) || (tok.length >= 3 && normText.includes(tok)));
      const hasNumericMatch =
        rawNums.length === 0 ||
        rawNums.some((n) => [n, ...(SYNONYMS[n] || [])].some((cand) => hits.includes(cand)));
      if (hits.length > 0 && hasNumericMatch) {
        score += Math.min(80, Math.max(25, Math.round((hits.length / tokens.length) * 80)));
      }
    }

    if (score > 0 && target.speakerId && t.speaker_id === target.speakerId) score += 30;
    const role = (speakerRoles && speakerRoles[t.speaker_id]) || t.role || "";
    if (score > 0 && Array.isArray(target.preferredRoles) && target.preferredRoles.includes(String(role).toLowerCase())) {
      score += 15;
    }
    if (
      target.startSec !== null &&
      target.startSec !== undefined &&
      startSec !== null &&
      target.startSec >= startSec &&
      (endSec === null || target.startSec <= endSec)
    ) {
      score += 40;
    }

    if (score > bestScore) {
      bestScore = score;
      bestIdx = idx;
    }
  });

  return bestScore > 0 ? bestIdx : -1;
}

export function getHighlightRanges(text, target) {
  const raw = String(text || "");
  const q = String(target?.quote || "").trim();
  if (!raw || !q) return [];

  const exactIdx = raw.toLowerCase().indexOf(q.toLowerCase());
  if (exactIdx !== -1) {
    return [[exactIdx, exactIdx + q.length]];
  }

  const tokens = expandSearchTokens(q).filter((tok) => tok.length >= 2 || /\d/.test(tok));
  if (tokens.length === 0) return [];

  const escaped = tokens.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const re = new RegExp(`\\b(?:${escaped.join("|")})(?:\\.0+)?\\b`, "gi");
  const ranges = [];
  let m;
  while ((m = re.exec(raw)) !== null) {
    ranges.push([m.index, m.index + m[0].length]);
  }
  return ranges;
}
