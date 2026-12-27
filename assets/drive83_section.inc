// Closed (Z, radius) meridian. The rear face of the plate is Z=0.
static int section83() {
    const SectionEdge edges[] = {
        // Initial Z and radius, driving expressions for Z and radius, arc radius.
#ifdef DRIVE83_ADAPTER
        // design_adapter.json: the rear pilot has negative Z but unsigned length.
        {-pilotH,             centerD/2,          "pilotH",             "",               ""},
        {-pilotH,             pilotD/2,           "",                   "pilotD/2",       ""},
        {0,                   pilotD/2,           "0",                  "",               ""},
        {0,                   outerD/2-rimC,      "",                   "outerD/2-rimC",  ""},
        {rimC,                outerD/2,           "rimC",               "outerD/2",       ""},
        {plateT-rimC,         outerD/2,           "plateT-rimC",        "",               ""},
        {plateT,              outerD/2-rimC,      "plateT",             "outerD/2-rimC",  ""},
        {plateT,              hubD/2,             "",                   "hubD/2",         ""},
        {plateT+hubH-hubC,    hubD/2,             "plateT+hubH-hubC",   "",               ""},
        {plateT+hubH,         hubD/2-hubC,        "plateT+hubH",        "hubD/2-hubC",    ""},
        {plateT+hubH,         centerD/2+boreC,    "",                   "centerD/2+boreC",""},
        {plateT+hubH-boreC,   centerD/2,          "plateT+hubH-boreC",  "centerD/2",      ""},
#else
        {0,                   centerD/2,          "0",                  "",               ""},
        {0,                   outerD/2,           "",                   "outerD/2",       ""},
        {plateT,              outerD/2,           "plateT",             "",               ""},
        {plateT,              hubD/2,             "",                   "hubD/2",         ""},
        {plateT+hubH,         hubD/2,             "plateT+hubH",        "",               ""},
        {plateT+hubH,         centerD/2,          "",                   "centerD/2",      ""},
#endif
    };
    return drivenRevolve(drivers83, edges);
}
