import { Robot, find, dist } from "./nav.mjs";
const [from, to] = process.argv.slice(2);
const goal = find(to),
  start = find(from);
if (!start || !goal) throw Error("Unknown endpoint");
const bot = new Robot(start);
bot.go(goal);
const frames = [];
for (let i = 0; i < 3600; i++) {
  frames.push(JSON.parse(JSON.stringify(bot.snapshot())));
  if (bot.phase === "arrived") break;
  bot.step(0.05);
}
if (
  bot.phase !== "arrived" ||
  dist(bot.p, goal) > 0.01 ||
  bot.p.f !== goal.f ||
  Math.cos(bot.p.yaw - goal.yaw) < 0.999 ||
  bot.speed !== 0
)
  throw Error("Docking failed");
process.stdout.write(JSON.stringify(frames));
