import { existsSync } from 'node:fs';

const dotnetPath = existsSync(new URL('./_framework/dotnet.js', import.meta.url))
  ? './_framework/dotnet.js'
  : './dotnet.js';

const { dotnet } = await import(dotnetPath);
const args = process.argv.slice(2);

const { getConfig, runMain } = await dotnet
  .withDiagnosticTracing(false)
  .withApplicationArguments(...args)
  .create();

const config = getConfig();
const exitCode = config?.mainAssemblyName
  ? await runMain(config.mainAssemblyName, args)
  : await runMain();
process.exit(exitCode);
