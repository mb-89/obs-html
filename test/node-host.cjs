// The test process's one Node.js (test/node_host.py): runs each script a test asks for in a worker
// thread of this process, so a test starts no process of its own.
//
// Reader: whoever changes how a test runs a Node script. One JSON request per stdin line, one JSON
// answer per stdout line, in order:
//   {"op": "run", "script": <path>, "argv": [...], "env": {...}}  runs the file as `node <path> argv`
//   {"op": "eval", "code": <JavaScript>}                         runs it as `node -e <code>`
//   {"op": "check", "script": <path>}                            compiles it as `node --check <path>`
// and answers {"code": <exit code>, "stdout": <text>, "stderr": <text>}. The worker shares this
// process's working directory, the repository's root.
"use strict";
const fs = require("node:fs");
const readline = require("node:readline");
const vm = require("node:vm");
const {Module} = require("node:module");
const {Worker} = require("node:worker_threads");

function collect(stream) {
  const parts = [];
  stream.setEncoding("utf8");
  stream.on("data", (part) => parts.push(part));
  return new Promise((resolve) => stream.on("end", () => resolve(parts.join(""))));
}

function run(request) {
  const options = {stdout: true, stderr: true, argv: request.argv || [],
    env: {...process.env, ...(request.env || {})}};
  const worker = request.op === "eval" ? new Worker(request.code, {...options, eval: true})
    : new Worker(request.script, options);
  let failure = "";
  worker.on("error", (error) => { failure = `${error && error.stack || error}\n`; });
  const exited = new Promise((resolve) => worker.on("exit", resolve));
  return Promise.all([exited, collect(worker.stdout), collect(worker.stderr)]).then(
    ([code, stdout, stderr]) => ({code: failure && !code ? 1 : code, stdout, stderr: stderr + failure}));
}

// As `node --check`: CommonJS first, then, where that fails, an ES module (Node's module
// detection); a module is parsed only, never linked or run (--experimental-vm-modules).
function check(request) {
  const source = fs.readFileSync(request.script, "utf8");
  try {
    new vm.Script(Module.wrap(source), {filename: request.script});
    return {code: 0, stdout: "", stderr: ""};
  } catch (error) {
    try {
      new vm.SourceTextModule(source, {identifier: request.script});
      return {code: 0, stdout: "", stderr: ""};
    } catch {
      return {code: 1, stdout: "", stderr: `${error.stack || error}\n`};
    }
  }
}

let queue = Promise.resolve();
readline.createInterface({input: process.stdin}).on("line", (line) => {
  const request = JSON.parse(line);
  queue = queue.then(() => (request.op === "check" ? check(request) : run(request)))
    .catch((error) => ({code: 1, stdout: "", stderr: `node-host.cjs: ${error.stack || error}\n`}))
    .then((answer) => process.stdout.write(JSON.stringify(answer) + "\n"));
});
