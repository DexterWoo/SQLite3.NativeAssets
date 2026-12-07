import { dotnet } from './_framework/dotnet.js';

const { getConfig, runMain } = await dotnet
  .withDiagnosticTracing(false)
  .create();

const config = getConfig();
const args = process.argv.slice(2);
const exitCode = await runMain(config.mainAssemblyName, args);
process.exit(exitCode);
