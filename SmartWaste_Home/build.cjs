const fs = require("fs"),
  esbuild = require("esbuild");
const js = esbuild.buildSync({
  entryPoints: ["app.js"],
  bundle: true,
  write: false,
  minify: true,
  legalComments: "inline",
}).outputFiles[0].text;
fs.writeFileSync(
  "web/index.html",
  fs
    .readFileSync("layout.html", "utf8")
    .replace("/*APP*/", () => js.replace(/<\/script/gi, "<\\/script")),
);

fs.copyFileSync("web/index.html", "../SmartWaste_Home.html");
