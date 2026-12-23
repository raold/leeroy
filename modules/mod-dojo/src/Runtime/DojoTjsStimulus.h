// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_TJS_STIMULUS_H
#define MOD_DOJO_TJS_STIMULUS_H
// The Temple of the Jade Serpent gate's in-world stimuli (task 10, S1-S7: wipe, quick kill, Lorewalker wipe, S7,
// restart, figments, entrance).
void AddSC_dojo_tjs_stimulus();
// True from a stimulus's start until its last phase: the TJS observer leaves a pending force to the sets instance
// after it (world thread only).
bool DojoTjsStimulusActive();
#endif
