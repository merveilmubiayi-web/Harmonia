process.on("unhandledRejection", (error) => {
  console.error(error && error.stack ? error.stack : error);
});

process.argv = [
  process.execPath,
  require.resolve("next/dist/bin/next"),
  "build",
];

require("next/dist/bin/next");
