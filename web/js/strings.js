/**
 * All English UI strings in one file.
 * Keep language calm, plain, skier-focused, and honest about what boot sensors can measure.
 * The name "Edgehold" appears once here (brand) and nowhere else in visible UI text.
 */
export const S = {
  brand: 'Edgehold',
  pageTitle: 'Run Review',

  // Primary navigation tabs (4 views)
  navLabel: 'Main views',
  tabs: {
    review: 'Review',
    turns: 'Turns',
    day: 'Day',
    files: 'Files',
  },

  // Top bar & settings
  textSizeLabel: 'Large text',
  textSizeShort: 'Aa+',
  textSizeOn: 'Large text: On',
  textSizeOff: 'Large text: Off',
  exampleBadge: 'Example data — not your skiing',
  newRunReady: 'New run ready',
  openNewRun: 'View newest run',

  // ReviewCard states (all 5 from SPEC.md & report.py)
  states: {
    warmup: {
      badge: 'Warm-up',
      label: 'First run',
      defaultHeadline: 'Learning your boots.',
      defaultObservation: 'First recorded run sets your baseline. Advice starts after a few runs.',
    },
    waiting: {
      badge: 'Waiting for data',
      label: 'Syncing boots',
      defaultHeadline: 'Waiting for turns from your boots.',
      defaultObservation: 'Advice stays held until the full run arrives so it never changes while you read.',
    },
    steady: {
      badge: 'Steady',
      label: 'No clear change',
      defaultHeadline: 'No clear difference from earlier runs.',
      defaultObservation: 'Turns look consistent with your baseline.',
    },
    focus: {
      badge: 'One thing to try',
      label: 'Next run',
      defaultHeadline: 'Keep both skis working together.',
      defaultObservation: '',
    },
    not_enough: {
      badge: 'Not enough data',
      label: 'Coaching paused',
      defaultHeadline: 'Not enough steady turns to compare.',
      defaultObservation: 'Too few clean turns on this run for a fair comparison.',
    },
  },

  // Review view labels & buttons
  review: {
    winPrefix: 'Progress: ',
    drillLabel: 'How to try it',
    seeTurns: 'See turns',
    prevRun: 'Previous run',
    nextRun: 'Next run',
    runOf: (idx, total) => `Run ${idx} of ${total}`,
    receivedPct: (pct) => `${pct}% synced`,
    waitingHint: 'Previous runs stay ready to read while this run finishes syncing.',
    noGyroNote: 'Accelerometer only: turn timing shown, boot tilt withheld.',
    flatRefNote: 'Flat reference passed today.',
    bootRefNote: 'Boot tilt centered per run.',
    noneRefNote: 'Boot tilt withheld for this run.',
    emptyTitle: 'No runs loaded yet.',
    emptyBody: 'Open a recorded .skr file from your boots, or load the example day to explore.',
    openFileCta: 'Open .skr file',
    loadExampleCta: 'Load example day',
  },

  // Turns view labels & buttons
  turns: {
    heading: 'Boot tilt',
    headingTimingOnly: 'Turn timing only',
    refSubtitle: {
      boot: 'Boot tilt · centered per run',
      flat: 'Boot tilt · flat reference',
      none: 'Boot tilt withheld · turn timing only',
    },
    pairSummary: (indices, total, dirs) => {
      const nums = indices.map((i) => i + 1).join('–');
      const label = indices.length > 1 ? 'Turns' : 'Turn';
      return `${label} ${nums} of ${total} · ${dirs.join(', ')}`;
    },
    axisRight: '▲ Right turn (tipped right)',
    axisLeft: '▼ Left turn (tipped left)',
    axisZero: '0°',
    legendRight: 'Right boot (solid)',
    legendLeft: 'Left boot (dashed)',
    legendSingleRight: 'Right boot',
    legendSingleLeft: 'Left boot',
    modeBoth: 'Both boots',
    modeRight: 'Right boot',
    modeLeft: 'Left boot',
    gapTag: 'GAP',
    gapNote: 'Missing samples are shown as blank gaps, never connected.',
    prevPair: 'Previous turns',
    nextPair: 'Next turns',
    backToReview: 'Back to review',
    textVersionHeading: 'Text version',
    noTurns: 'No turns were detected in this run.',
    timingWithheldExplain: 'Boot tilt angles are withheld for this run (no flat/boot tilt reference or no gyro). Turn timing is shown below.',
    turnRight: 'Right',
    turnLeft: 'Left',
    excludedLabels: {
      entry: 'entry turn',
      exit: 'exit turn',
      gap: 'contains gap',
      rough: 'rough snow',
      slow: 'slow speed',
      low_confidence: 'low confidence',
    },
    lagText: (ms, firstBoot) => `${firstBoot} boot led across zero by about ${ms} ms.`,
    gapTextSingle: (ms) => `One data gap of ${ms} ms is marked and left unconnected.`,
    gapTextPlural: (count) => `${count} data gaps are marked and left unconnected.`,
    peakText: (side, rightDeg, leftDeg) => {
      const parts = [];
      if (rightDeg !== null) parts.push(`+${Math.round(rightDeg)}° right`);
      if (leftDeg !== null) parts.push(`−${Math.round(Math.abs(leftDeg))}° left`);
      return parts.length ? `${side} boot peaked at ${parts.join(' and ')}.` : `${side} boot had no samples in this window.`;
    },
  },

  // Day view labels
  day: {
    heading: 'Today’s runs',
    subtitle: 'Every metric is compared with your own earlier runs, never a fixed target or overall score.',
    runsHeading: 'Runs',
    tapToReview: 'Open review',
    noRuns: 'No runs in this session yet.',
    baselineTag: 'Baseline',
    steadyTag: 'Similar to earlier',
    comparedToEarlier: 'vs your earlier runs',
    trendNote: 'Needs 3+ comparable runs',
    withheldValue: 'Withheld',
    needsFlatRef: 'Needs a flat reference today',
    diffMountNote: 'Different boot clip-on (not compared on tilt)',
    notMeasuredHeading: 'What this does not measure',
    notMeasuredIntro: 'Two boot motion sensors measure boot tilt and turn timing. They cannot see pressure, snow force, or upper-body posture:',
    notMeasuredItems: [
      'Fore-aft balance',
      'Left/right weight split',
      'Force in newtons',
      'Skid angle in degrees',
      'Hips, shoulders, and hands',
      'One overall score',
    ],
    metrics: {
      turn_count: { label: 'Turns', unit: '', kind: 'context' },
      turn_duration_s: { label: 'Turn time', unit: 's', kind: 'context' },
      edge_travel_deg: { label: 'Boot tilt travel', unit: '°', kind: 'context' },
      speed_mps: { label: 'Speed', unit: 'm/s', kind: 'context' },
      turn_radius_m: { label: 'Turn radius', unit: 'm', kind: 'context' },
      rhythm_cv: { label: 'Rhythm spread', unit: '', kind: 'technique' },
      boot_lag_s: { label: 'Boot-to-boot lag', unit: 'ms', kind: 'technique' },
      inside_ski_slope: { label: 'Inside-ski match', unit: '', kind: 'technique' },
      wedge_deg: { label: 'Wedge angle', unit: '°', kind: 'technique' },
      lr_edge_diff_deg: { label: 'Left/right difference', unit: '°', kind: 'technique' },
    },
    metricKindLabels: {
      context: 'Run context (never praised or criticised)',
      technique: 'Technique',
    },
  },

  // Files view labels & messages
  files: {
    heading: 'Files & data',
    intro: 'Everything stays on your device. No account, no cloud, no network.',
    openHeading: 'Open',
    openBtn: 'Open .skr or .json file',
    openHint: 'Opens a recorded .skr file (via the local analysis engine) or a saved RunReport .json.',
    exampleBtn: 'Load example day',
    exampleHint: 'Loads 6 synthetic runs labelled as example data, covering every review state.',
    exportHeading: 'Export',
    exportBtn: 'Export everything (.zip)',
    exportHint: 'Downloads all loaded run reports, review cards, and any opened .skr files in one plain zip.',
    exportEmpty: 'Nothing to export yet. Load a file or the example day first.',
    exportDone: (name, count) => `Saved ${name} (${count} files).`,
    deleteHeading: 'Delete',
    deleteCurrentBtn: 'Delete current run',
    deleteAllBtn: 'Delete all loaded data',
    deleteConfirmPrompt: 'Remove all loaded runs and recordings from this screen?',
    deleteConfirmYes: 'Yes, delete all',
    deleteConfirmCancel: 'Cancel',
    deletedAllStatus: 'All loaded runs were removed.',
    deletedOneStatus: (id) => `Removed run ${id}.`,
    engineStatusLabel: 'Analysis status',
    engineWorking: (name) => `Analysing ${name}…`,
    engineNoBackend: (name) =>
      `Opened ${name}, but no local .skr analysis engine is attached to this standalone page. Run inside the phone app / Pyodide host to analyse .skr files, or open a saved .json report.`,
    jsonLoaded: (count) => `Loaded ${count} ${count === 1 ? 'run' : 'runs'} from JSON.`,
    jsonError: (msg) => `Could not read that file: ${msg}`,
    unsupportedFile: 'Choose a .skr recording or a .json report file.',
  },

  // Export README text
  exportReadme: {
    header: 'Exported Ski Run Data',
    exampleWarning: 'NOTE: This archive contains synthetic EXAMPLE DATA, not real skiing.',
    realNote: 'This archive contains run reports and review cards from your device.',
    contents: [
      'runs.json  — all RunReport objects in chronological order',
      'cards.json — all ReviewCard objects in chronological order',
      'runs/      — one .report.json and .card.json per run',
      'recordings/ — any raw .skr files opened in this session',
    ],
  },
};
