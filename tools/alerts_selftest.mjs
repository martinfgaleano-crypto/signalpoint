// Self-test for supabase/functions/alerts/fx.js. Run: node tools/alerts_selftest.mjs
import { parseFx, crossed, lastTwo, latestByEmail, stopSource } from "../supabase/functions/alerts/fx.js";
let fail = 0;
const eq = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) fail++; console.log((ok ? "ok   " : "FAIL ") + name + ": " + JSON.stringify(got)); };
eq("parse up", parseFx("plans fx:up:4200"), { dir: "up", n: 4200 });
eq("parse down decimal", parseFx("plans fx:down:3800.5"), { dir: "down", n: 3800.5 });
eq("parse off", parseFx("plans fx:off"), null);
eq("parse none", parseFx("plans"), null);
eq("parse out of range", parseFx("plans fx:up:42"), null);
// up 3500: yesterday 3480, today 3510 -> fires; already above yesterday -> does not fire again
eq("up crosses", crossed({ dir: "up", n: 3500 }, 3480, 3510), true);
eq("up exactly at number", crossed({ dir: "up", n: 3500 }, 3480, 3500), true);
eq("up already above", crossed({ dir: "up", n: 3500 }, 3505, 3510), false);
eq("up still below", crossed({ dir: "up", n: 3500 }, 3480, 3490), false);
eq("down crosses", crossed({ dir: "down", n: 3450 }, 3460, 3440), true);
eq("down already below", crossed({ dir: "down", n: 3450 }, 3440, 3430), false);
eq("bad data", crossed({ dir: "up", n: 3500 }, 0, 3510), false);
eq("last two", lastTwo([["2026-12-05", 3523.12], ["2026-12-08", 3490.52], ["2026-12-10", 3486.37]]), { prev: ["2026-12-08", 3490.52], cur: ["2026-12-10", 3486.37] });
eq("last two short", lastTwo([["2026-12-10", 1]]), null);
eq("newest row per email", latestByEmail([{ id: 1, email: "A@x.co", source: "plans fx:up:4000" }, { id: 2, email: "a@x.co", source: "plans fx:down:3000" }]).map((r) => r.id), [2]);
eq("stop", stopSource("plans fx:up:4200"), "plans fx:off");
console.log(fail ? fail + " FAILED" : "all passed");
process.exit(fail ? 1 : 0);
