/**
 * An agent says "done" five times. The rules in src/core answer each time.
 *
 * Run it with `npm run example`, or `proof-of-done demo` once the command line is
 * installed. It needs no Jira site and no account: it calls the same functions the
 * Jira app calls, on a contract held in memory. The story is in src/local/demo.ts.
 */
import { runDemo } from '../src/local/demo';

if (!runDemo((line) => console.log(line))) process.exitCode = 1;
