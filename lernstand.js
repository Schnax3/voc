// Level, Erfolge und Lernstand (nur lokal im Browser, localStorage "vk:lern").
// app.js ruft lernstandStart/-Answer/-Undo/-Round auf und zeigt auf der Startseite lernstandPanel().
const LERN_KEY = 'vk:lern';
const XP_GOOD = 10, XP_BAD = 2, XP_MASTERED = 25; // Punkte: richtig, falsch (für den Versuch), Karte erreicht Kasten 5
const lernLevel = xp => Math.floor(Math.sqrt(Math.max(0, xp) / 60)) + 1;
const lernXpAt = level => 60 * (level - 1) ** 2; // ab so vielen Punkten beginnt das Level
const ERFOLGE = [
  { id: 'first', icon: '🌱', name: 'Erster Schritt', desc: 'Die erste Karte beantwortet', ok: d => d.answers >= 1 },
  { id: 'a100', icon: '📚', name: 'Fleißig', desc: '100 Karten beantwortet', ok: d => d.answers >= 100 },
  { id: 'a500', icon: '🏋️', name: 'Ausdauer', desc: '500 Karten beantwortet', ok: d => d.answers >= 500 },
  { id: 'a2000', icon: '🚀', name: 'Vokabel-Profi', desc: '2000 Karten beantwortet', ok: d => d.answers >= 2000 },
  { id: 's3', icon: '🔥', name: 'Dranbleiber', desc: '3 Tage in Folge geübt', ok: () => streakDays() >= 3 },
  { id: 's7', icon: '🔥', name: 'Wochenserie', desc: '7 Tage in Folge geübt', ok: () => streakDays() >= 7 },
  { id: 's30', icon: '🏆', name: 'Monatsserie', desc: '30 Tage in Folge geübt', ok: () => streakDays() >= 30 },
  { id: 'm10', icon: '⭐', name: 'Gemeistert I', desc: '10 Karten bis Kasten 5 gebracht', ok: d => d.mastered >= 10 },
  { id: 'm50', icon: '🌟', name: 'Gemeistert II', desc: '50 Karten bis Kasten 5 gebracht', ok: d => d.mastered >= 50 },
  { id: 'm200', icon: '💫', name: 'Gemeistert III', desc: '200 Karten bis Kasten 5 gebracht', ok: d => d.mastered >= 200 },
  { id: 'goal', icon: '🎯', name: 'Ziel erreicht', desc: 'Das Tagesziel erreicht', ok: d => d.goals >= 1 },
  { id: 'perfect', icon: '💎', name: 'Fehlerfrei', desc: 'Eine Runde mit mindestens 10 Karten ganz ohne Fehler', ok: d => d.perfect >= 1 },
  { id: 'lv5', icon: '👑', name: 'Level 5', desc: 'Level 5 erreicht', ok: d => lernLevel(d.xp) >= 5 },
];
let lernD = (() => {
  const saved = LS.get(LERN_KEY, null);
  return { xp: 0, answers: 0, mastered: 0, goals: 0, perfect: 0, goalDay: '', ach: {}, ...(saved && typeof saved === 'object' ? saved : {}) };
})();
let lernRoundStart = lernD.xp;
const lernSave = () => LS.set(LERN_KEY, lernD);

function lernCheck() {
  const fresh = ERFOLGE.filter(e => !lernD.ach[e.id] && e.ok(lernD));
  fresh.forEach(e => { lernD.ach[e.id] = dayKey(new Date()); });
  return fresh;
}
function lernNotify(before, fresh) {
  const lines = [];
  const level = lernLevel(lernD.xp);
  if (level > before) lines.push(`⬆️ Level ${level} erreicht!`);
  fresh.forEach(e => lines.push(`${e.icon} Erfolg: ${e.name}`));
  if (lines.length && typeof showToast === 'function') showToast(lines.join(' · '));
}

// Eine Karte wurde bewertet. Gibt den Gewinn zurück, damit "Zurück" ihn wieder abziehen kann.
function lernstandAnswer(good, prevBox, newBox) {
  const before = lernLevel(lernD.xp), mastered = good && newBox >= 5 && prevBox < 5 ? 1 : 0;
  const xp = (good ? XP_GOOD : XP_BAD) + (mastered ? XP_MASTERED : 0);
  lernD.xp += xp; lernD.answers++; lernD.mastered += mastered;
  const goal = typeof goalToday === 'function' ? goalToday() : 0, today = dayKey(new Date());
  if (goal > 0 && (S[today] || 0) >= goal && lernD.goalDay !== today) { lernD.goalDay = today; lernD.goals++; }
  const fresh = lernCheck();
  lernSave(); lernNotify(before, fresh);
  return { xp, mastered };
}
function lernstandUndo(gain) {
  if (!gain) return;
  lernD.xp = Math.max(0, lernD.xp - gain.xp); lernD.answers = Math.max(0, lernD.answers - 1); lernD.mastered = Math.max(0, lernD.mastered - gain.mastered);
  lernSave(); // einmal vergebene Erfolge bleiben
}
function lernstandStart() { lernRoundStart = lernD.xp; }
// Rundenende: HTML-Zeile mit Punkten; zählt fehlerfreie Runden
function lernstandRound({ total, first }) {
  const before = lernLevel(lernRoundStart);
  if (total >= 10 && first === total) lernD.perfect++;
  const fresh = lernCheck(), level = lernLevel(lernD.xp);
  lernSave();
  const gained = lernD.xp - lernRoundStart;
  const news = [level > before ? `<br>⬆️ Level ${level} erreicht!` : '', ...fresh.map(e => `<br>${e.icon} Neuer Erfolg: <b>${e.name}</b>`)].join('');
  return `<p class="mut lern-round">+${gained} Punkte in dieser Runde · Level ${level}${news}</p>`;
}

function lernstandPanel(slot) {
  if (!slot) return;
  const xp = lernD.xp, level = lernLevel(xp), from = lernXpAt(level), to = lernXpAt(level + 1);
  const pct = Math.round((xp - from) / (to - from) * 100), got = ERFOLGE.filter(e => lernD.ach[e.id]).length;
  slot.innerHTML = `<section class="lern" aria-label="Level und Erfolge">
    <div class="lern-h"><b>Level ${level}</b><span class="mut">${xp} Punkte · noch ${to - xp} bis Level ${level + 1}</span></div>
    <div class="progress" role="progressbar" aria-label="Fortschritt zum nächsten Level" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><i style="width:${pct}%"></i></div>
    <details class="lern-ach"><summary>Erfolge (${got} von ${ERFOLGE.length})</summary>
      <ul>${ERFOLGE.map(e => `<li class="${lernD.ach[e.id] ? 'on' : 'off'}"><span class="ico" aria-hidden="true">${lernD.ach[e.id] ? e.icon : '🔒'}</span><span><b>${e.name}</b><span class="mut">${e.desc}</span></span></li>`).join('')}</ul>
      <p class="hint">Punkte: richtig +${XP_GOOD}, falsch +${XP_BAD}, Karte erreicht Kasten 5 +${XP_MASTERED}. Alles bleibt nur auf diesem Gerät.</p>
    </details></section>`;
}
