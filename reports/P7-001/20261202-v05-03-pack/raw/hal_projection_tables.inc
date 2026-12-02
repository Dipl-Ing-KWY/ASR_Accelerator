static const Phase out_phases[] = {{true, 0, 5, 8, 32}, {false, 0, 5, 40, 32}};
static const Phase ffn3_phases[] = {{true, 0, 5, 8, 32}, {false, 0, 5, 40, 32}};
static const Work out_works[] = {{0, 72, 36, 0, 0, 3, 3}};
static const Work ffn3_works[] = {{0, 72, 36, 0, 0, 3, 3}};
static const Profile out_profile = {3, 5, 3, 15, 15, 8, 4, 0, 72, 36, 36,
    out_works, 1, out_phases, 2, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"};
static const Profile ffn3_profile = {3, 5, 3, 15, 15, 8, 4, 0, 72, 36, 36,
    ffn3_works, 1, ffn3_phases, 2, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"};
