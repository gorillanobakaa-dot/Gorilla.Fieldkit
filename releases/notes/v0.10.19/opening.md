## What this is

Fieldkit v0.10.19 loads agent skills only when they are needed, keeps long command output short, ships several branches of one job as a single pull request, and stops a guarded job when the fan state is unknown.

## Should you download it?

Yes, if your coding agents spend many tokens on skill descriptions or long command output, if you run heavy jobs on a ThinkPad with Gorilla TPFanControl, or if you tune local models with LM Studio.

## Why this matters

Every token an agent reads costs money, and every extra pull request costs another CI run. A heavy job should also not continue when neither the fan control nor the BIOS confirms that the fan is working.
