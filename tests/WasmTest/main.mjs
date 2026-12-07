import { existsSync } from 'node:fs';

const dotnetPath = existsSync(new URL('./_framework/dotnet.js', import.meta.url))
  ? './_framework/dotnet.js'
  : './dotnet.js';

const { dotnet } = await import(dotnetPath);

const { getConfig, runMain } = await dotnet
  .withDiagnosticTracing(false)
  .create();

const config = getConfig();
const args = process.argv.slice(2);
const exitCode = await runMain(config.mainAssemblyName, args);
process.exit(exitCode);
