import Foundation

/// Interface, notice and session language (web `UiLanguage`). One choice drives the interface, the session/OCR
/// language, warnings and spoken notices; speech recognition follows it unless automatic detection is on.
enum UILanguage: String, CaseIterable, Identifiable, Codable, Sendable {
    case en, fr, ar
    var id: String { rawValue }
    var name: String { switch self { case .en: "English"; case .fr: "Français"; case .ar: "العربية" } }
    var isRTL: Bool { self == .ar }
    var locale: Locale { Locale(identifier: rawValue) }
    var answerLanguage: AnswerLanguage { AnswerLanguage(rawValue: rawValue) ?? .english }
    var text: LiveText { LiveText.all[self] ?? LiveText.en }
}

/// What the Live assistant is doing now (web LiveAssistant `Phase`). Title and hint are spoken-style copy.
enum LivePhase: String, CaseIterable, Sendable {
    case starting, calibrating, listening, hearing, thinking, preparing, speaking, warning, notice, resuming
    case manual, recording, paused, stopped, offline, micUnavailable, cameraUnavailable, switching, micOff

    func copy(_ language: UILanguage) -> (title: String, hint: String) {
        let table = LivePhase.copy[language] ?? LivePhase.copy[.en]!
        return table[self] ?? LivePhase.copy[.en]![self] ?? (rawValue, "")
    }
    /// Phases with something audible in progress (the microphone is paused).
    var isAudible: Bool { [.speaking, .warning, .notice, .preparing].contains(self) }

    private static let copy: [UILanguage: [LivePhase: (String, String)]] = [
        .en: [
            .starting: ("Starting…", "Opening the camera and microphone."), .calibrating: ("Getting ready", "Measuring background noise. Stay quiet for a moment."),
            .listening: ("Listening", "Ask your question out loud."), .hearing: ("Hearing you…", "Keep talking. A short pause sends your question."),
            .thinking: ("Thinking…", "Looking at the current view."), .speaking: ("Speaking", "The microphone is paused while the answer plays."),
            .warning: ("Obstacle warning", "The microphone is paused while the warning plays."), .notice: ("Speaking", "The microphone is paused while I speak."),
            .preparing: ("Preparing speech", "Generating the spoken answer."), .resuming: ("Listening again…", "Getting ready for your next question."),
            .manual: ("Recording", "Speak, then press Send question."), .recording: ("Recording", "Speak, then press Send question."),
            .paused: ("Paused", "Hands-free listening is off. Use Ask."), .stopped: ("Camera stopped", "Restart the camera or press Stop Live."),
            .offline: ("Connection lost", "Reconnecting to the laptop… Obstacle warnings are paused."),
            .micUnavailable: ("Microphone unavailable", "Allow microphone access, then press Retry microphone."),
            .micOff: ("Microphone off", "The camera keeps watching. Turn the microphone on to ask by voice."),
            .cameraUnavailable: ("Camera unavailable", "Allow camera access, then press Start Camera again."),
            .switching: ("Changing language…", "The microphone is paused for a moment."),
        ],
        .fr: [
            .starting: ("Démarrage…", "Ouverture de la caméra et du micro."), .calibrating: ("Préparation", "Mesure du bruit ambiant. Restez silencieux un instant."),
            .listening: ("À l’écoute", "Posez votre question à voix haute."), .hearing: ("Je vous écoute…", "Continuez. Une courte pause envoie la question."),
            .thinking: ("Réflexion…", "Analyse de la vue actuelle."), .speaking: ("Réponse", "Le micro est en pause pendant la réponse."),
            .warning: ("Alerte obstacle", "Le micro est en pause pendant l’alerte."), .notice: ("Je parle", "Le micro est en pause pendant que je parle."),
            .preparing: ("Préparation de la voix", "Génération de la réponse parlée."), .resuming: ("De nouveau à l’écoute…", "Prêt pour la question suivante."),
            .manual: ("Enregistrement", "Parlez, puis appuyez sur Envoyer."), .recording: ("Enregistrement", "Parlez, puis appuyez sur Envoyer."),
            .paused: ("En pause", "Écoute mains libres désactivée."), .stopped: ("Caméra arrêtée", "Redémarrez la caméra ou appuyez sur Arrêter."),
            .offline: ("Connexion perdue", "Reconnexion à l’ordinateur… Alertes d’obstacles en pause."),
            .micUnavailable: ("Micro indisponible", "Autorisez le micro, puis appuyez sur Réessayer le micro."),
            .micOff: ("Micro coupé", "La caméra continue. Activez le micro pour poser une question à voix haute."),
            .cameraUnavailable: ("Caméra indisponible", "Autorisez la caméra, puis appuyez de nouveau sur Démarrer la caméra."),
            .switching: ("Changement de langue…", "Le micro est en pause un instant."),
        ],
        .ar: [
            .starting: ("جارٍ البدء…", "فتح الكاميرا والميكروفون."), .calibrating: ("تجهيز", "قياس الضجيج المحيط. ابقَ صامتًا للحظة."),
            .listening: ("أستمع", "اطرح سؤالك بصوت عالٍ."), .hearing: ("أسمعك…", "تابع الكلام. توقف قصير يرسل سؤالك."),
            .thinking: ("أفكر…", "أنظر إلى المشهد الحالي."), .speaking: ("أتحدث", "الميكروفون متوقف أثناء الإجابة."),
            .warning: ("تنبيه عائق", "الميكروفون متوقف أثناء التنبيه."), .notice: ("أتحدث", "الميكروفون متوقف أثناء حديثي."),
            .preparing: ("تجهيز الصوت", "إنشاء الإجابة المنطوقة."), .resuming: ("أستمع من جديد…", "جاهز لسؤالك التالي."),
            .manual: ("تسجيل", "تحدث ثم اضغط إرسال."), .recording: ("تسجيل", "تحدث ثم اضغط إرسال."),
            .paused: ("متوقف مؤقتًا", "الاستماع التلقائي متوقف."), .stopped: ("الكاميرا متوقفة", "أعد تشغيل الكاميرا أو اضغط إيقاف."),
            .offline: ("انقطع الاتصال", "جارٍ إعادة الاتصال بالحاسوب… تنبيهات العوائق متوقفة."),
            .micUnavailable: ("الميكروفون غير متاح", "اسمح بالوصول إلى الميكروفون ثم اضغط أعد محاولة الميكروفون."),
            .micOff: ("الميكروفون مغلق", "تستمر الكاميرا في العمل. شغّل الميكروفون لطرح سؤال بالصوت."),
            .cameraUnavailable: ("الكاميرا غير متاحة", "اسمح بالوصول إلى الكاميرا ثم اضغط تشغيل الكاميرا من جديد."),
            .switching: ("جارٍ تغيير اللغة…", "الميكروفون متوقف للحظة."),
        ],
    ]
}

/// Fixed spoken notices: identical to web `NOTICES` and backend awareness.py NOTICES (the server can speak them by
/// key). First person and brief.
enum NoticeKey: String, CaseIterable, Sendable {
    case test, limited_dark, limited_blur, limited_plain, limited_bright, limited_stalled, restored, ready, not_heard
    case view_dark, view_unclear, view_none, failed, busy, listening_paused, mic_unavailable, camera_stopped, no_memory, on_battery

    func text(_ language: UILanguage) -> String { (NoticeKey.table[self] ?? [:])[language] ?? (NoticeKey.table[self] ?? [:])[.en] ?? "" }

    private static let table: [NoticeKey: [UILanguage: String]] = [
        .test: [.en: "This is a test of the warning sound.", .fr: "Ceci est un test du son d'alerte.", .ar: "هذه تجربة لصوت التنبيه."],
        .limited_dark: [.en: "It's too dark for me to see. I can't warn you about obstacles.", .fr: "Il fait trop sombre, je ne vois rien. Je ne peux pas signaler les obstacles.", .ar: "المكان مظلم جدًا ولا أستطيع الرؤية. لا يمكنني تنبيهك إلى العوائق."],
        .limited_blur: [.en: "My view is blurry. Please hold the camera steady.", .fr: "Ma vue est floue. Tenez la caméra immobile, s’il vous plaît.", .ar: "الرؤية غير واضحة. ثبّت الكاميرا من فضلك."],
        .limited_plain: [.en: "I can only see a plain surface. I can't see what is ahead.", .fr: "Je ne vois qu’une surface unie. Je ne peux pas voir ce qu’il y a devant.", .ar: "لا أرى سوى سطح أملس. لا أستطيع رؤية ما أمامك."],
        .limited_bright: [.en: "The light is too bright for me to see.", .fr: "La lumière est trop forte, je ne vois rien.", .ar: "الضوء قوي جدًا ولا أستطيع الرؤية."],
        .limited_stalled: [.en: "I'm not getting new images. Please check the camera.", .fr: "Je ne reçois plus d’images. Vérifiez la caméra, s’il vous plaît.", .ar: "لا تصلني صور جديدة. تحقّق من الكاميرا من فضلك."],
        .restored: [.en: "I can see again.", .fr: "Je vois de nouveau.", .ar: "عادت الرؤية."],
        .ready: [.en: "I'm listening. Ask me anything.", .fr: "Je vous écoute. Posez votre question.", .ar: "أنا أستمع إليك. اسألني ما تشاء."],
        .not_heard: [.en: "Sorry, I didn't catch that. Please ask again.", .fr: "Pardon, je n’ai pas compris. Pouvez-vous répéter ?", .ar: "عذرًا، لم أفهم. أعد السؤال من فضلك."],
        .view_dark: [.en: "It's too dark for me to see right now.", .fr: "Il fait trop sombre pour que je voie en ce moment.", .ar: "المكان مظلم جدًا ولا أستطيع الرؤية الآن."],
        .view_unclear: [.en: "I can't see clearly right now. Hold the camera steady and ask again.", .fr: "Je ne vois pas bien en ce moment. Tenez la caméra immobile et reposez la question.", .ar: "لا أرى بوضوح الآن. ثبّت الكاميرا وأعد السؤال."],
        .view_none: [.en: "I'm not getting images from the camera. Please check it and ask again.", .fr: "Je ne reçois pas d’images de la caméra. Vérifiez-la et reposez la question.", .ar: "لا تصلني صور من الكاميرا. تحقّق منها وأعد السؤال."],
        .failed: [.en: "Sorry, something went wrong. Please ask again.", .fr: "Désolé, un problème est survenu. Reposez la question.", .ar: "عذرًا، حدث خطأ. أعد السؤال من فضلك."],
        .busy: [.en: "I'm still working on your last question.", .fr: "Je traite encore votre question précédente.", .ar: "ما زلت أعالج سؤالك السابق."],
        .listening_paused: [.en: "I've stopped listening after several problems. Press Ask to try again.", .fr: "J'ai arrêté d'écouter après plusieurs problèmes. Appuyez sur Parler pour réessayer.", .ar: "توقفت عن الاستماع بعد عدة مشكلات. اضغط زر اسأل للمحاولة من جديد."],
        .mic_unavailable: [.en: "I can't use the microphone. Please check its permission.", .fr: "Je ne peux pas utiliser le micro. Vérifiez son autorisation.", .ar: "لا أستطيع استخدام الميكروفون. تحقّق من الإذن من فضلك."],
        .camera_stopped: [.en: "The camera has stopped. I can no longer see.", .fr: "La caméra s'est arrêtée. Je ne vois plus rien.", .ar: "توقفت الكاميرا. لم أعد أستطيع الرؤية."],
        .no_memory: [.en: "I don't remember seeing anything like that.", .fr: "Je ne me souviens pas d'avoir vu cela.", .ar: "لا أتذكر أنني رأيت شيئًا كهذا."],
        .on_battery: [.en: "Your computer is running on battery, so my answers may be slow. Plug in the charger for faster answers.", .fr: "L'ordinateur fonctionne sur batterie, mes réponses peuvent être lentes. Branchez le chargeur pour des réponses plus rapides.", .ar: "الحاسوب يعمل على البطارية، لذلك قد تتأخر إجاباتي. صِل الشاحن لإجابات أسرع."],
    ]
}

/// Spoken only by the phone's own voice: the computer may be unreachable (web `CLIENT_NOTICES`).
enum ClientNotice: String, Sendable {
    case connection_lost, connection_restored, camera_unavailable
    func text(_ language: UILanguage) -> String {
        switch (self, language) {
        case (.connection_lost, .en): "I've lost the connection to the laptop. I can't warn you about obstacles."
        case (.connection_lost, .fr): "J'ai perdu la connexion avec l'ordinateur. Je ne peux pas signaler les obstacles."
        case (.connection_lost, .ar): "انقطع الاتصال بالحاسوب. لا يمكنني تنبيهك إلى العوائق."
        case (.connection_restored, .en): "I'm connected to the laptop again."
        case (.connection_restored, .fr): "Je suis de nouveau connecté à l'ordinateur."
        case (.connection_restored, .ar): "عاد الاتصال بالحاسوب."
        case (.camera_unavailable, .en): "I can't use the camera. Please allow camera access, then press Start Camera."
        case (.camera_unavailable, .fr): "Je ne peux pas utiliser la caméra. Autorisez l'accès à la caméra, puis appuyez sur Démarrer la caméra."
        case (.camera_unavailable, .ar): "لا أستطيع استخدام الكاميرا. اسمح بالوصول إلى الكاميرا ثم اضغط تشغيل الكاميرا."
        }
    }
}

/// Interface copy (web i18n.ts + appStrings.ts; native-only lines translated the same way). Diagnostics stay English.
struct LiveText: Sendable {
    // Navigation and Home
    var navHome, navVoice, navMemory, navHelp, navSettings: String
    var tagline, greeting, greetingSub, greetingLive, badge, heroTitle, heroText: String
    var startCamera, starting, stopLive, startHint: String
    var pillReady, pillStarting, pillLive, pillStopping, pillOffline, pillPairing, pillWarning: String
    var quick, qaVoice, qaVoiceText, qaMemory, qaMemoryText, qaHelp, qaHelpText, qaSettings, qaSettingsText: String
    var languageLabel, consent, safety, safetyShort: String
    // Pairing (native: the address of the computer plus the six-digit code)
    var connectTitle, connectText, addressLabel, testConnection, reachable, pairTitle, pairText, pairCode, pairButton, pairing, paired, pairRules: String
    var disconnect, cleanupPending, retryCleanup: String
    // Voice and conversation
    var voiceTitle, voiceIdle, speakingIn, autoDetected: String
    var ask, send, speakAgain, stopSpeaking, restartCamera, retryMic, hide, show: String
    var micOn, micOff, conversation, you, assistant, emptyConversation, cameraView, previewNote, previewWaiting: String
    var statusCamera, statusMicrophone, statusAwareness, statusPrivacy, privacyOn, privacyFailed, privacyWaiting: String
    var live, off, startingShort, listening, muted, hearing, paused, unavailable, recording: String
    var watching, directionNeeded, notWatching, alertsOff, inView, limited, limitedTitle, offlineLimited: String
    var alertTitle, noAlert, memoryFrom, memoryOthers, battery, awakeNote, blackImage, shortcuts: String
    var warningInterrupted, shortSound, tooShort, historicalNext: String
    // Memory
    var memoryTitle, memoryIntro, memoryIdle, signs, noSigns, framesTitle, noFrames, questions, noQuestions, search: String
    var onDoor, nearDoor, askAbout, viewImage, historicalNote, useCurrent, savedView, liveView, refresh: String
    // Settings
    var settingsTitle, sLanguage, sSpeech, sWarnings, sScreenReader, sDisplay, sCamera, sPrivacy, sConnection, sAdvanced: String
    var autoDetect, speakAnswersToggle, speakAnswersHint, handsFreeToggle, cuesToggle, alertsToggle, speakAlertsToggle: String
    var directionLabel, directionAuto, directionForward, directionUnknown, directionHint: String
    var screenReaderToggle, screenReaderHint, theme, themeSystem, themeLight, themeDark: String
    var textSize, textStandard, textLarge, textXlarge, motion, motionHint, lowPower, lowPowerHint: String
    var cameraChoice, backCamera, frontCamera, showPreview, testSound, cameraLiveOnly, privacyText, stopDelete, notLive: String
    var voiceChoice, voiceAutomatic, voiceLaptop, voiceQualityHint, speechRate, languageSwitching, languageChanged, languageFailed, stoppedHidden: String
    var diagnostics, diagnosticsLiveOnly, developerTools, developerText: String
    var limitedReasons: [String: String]

    static let all: [UILanguage: LiveText] = [.en: en, .fr: fr, .ar: ar]

    static let en = LiveText(
        navHome: "Home", navVoice: "Voice", navMemory: "Memory", navHelp: "Help", navSettings: "Settings",
        tagline: "AI Visual Assistant", greeting: "Hello!", greetingSub: "How can I help you today?", greetingLive: "I am with you.",
        badge: "Camera + Voice", heroTitle: "See the world out loud",
        heroText: "Point your camera, ask a question, and let WorldOutLoud describe your surroundings.",
        startCamera: "Start Camera", starting: "Starting…", stopLive: "Stop Live",
        startHint: "Starts the camera and microphone on this iPhone. iOS asks for permission first.",
        pillReady: "Ready", pillStarting: "Starting", pillLive: "Live", pillStopping: "Stopping", pillOffline: "Connection lost", pillPairing: "Not paired", pillWarning: "Warning",
        quick: "Quick actions", qaVoice: "Ask a question", qaVoiceText: "Talk, and hear what is around you.",
        qaMemory: "Visual memory", qaMemoryText: "Signs and text I noticed.", qaHelp: "How to use", qaHelpText: "Getting started and safety.",
        qaSettings: "Settings", qaSettingsText: "Language, voice and warnings.",
        languageLabel: "Language",
        consent: "I agree to send camera images and my spoken questions to this computer. Faces are covered before images are shown or kept. Selected images, text and answers are kept for up to 15 minutes and deleted when I press Stop Live.",
        safety: "WorldOutLoud reports what the camera sees. It cannot confirm that a path is clear or safe and does not replace a cane or guide dog.",
        safetyShort: "Not a mobility aid: keep using your cane or guide dog. No warning does not mean the way is clear.",
        connectTitle: "Connect to your computer", connectText: "Enter the HTTPS address printed by the computer running WorldOutLoud, including the port.",
        addressLabel: "Computer address (HTTPS)", testConnection: "Test Connection", reachable: "Computer reachable. Enter the six-digit code shown on it.",
        pairTitle: "Pair this phone", pairText: "Enter the six-digit code shown on the computer (terminal, or Settings › Use your phone).",
        pairCode: "Pairing code", pairButton: "Pair", pairing: "Pairing…", paired: "Phone paired. You can start the camera.",
        pairRules: "Codes last 15 minutes and work once. After five wrong attempts, wait 30 seconds and get a new code.",
        disconnect: "Disconnect this phone", cleanupPending: "Capture is stopped, but the computer has not confirmed deletion yet.", retryCleanup: "Retry session deletion",
        voiceTitle: "Voice", voiceIdle: "Start the camera, then just talk. I answer out loud and warn you about obstacles I see.",
        speakingIn: "Speaking in", autoDetected: "detected automatically",
        ask: "Ask", send: "Send question", speakAgain: "Speak again", stopSpeaking: "Stop speaking", restartCamera: "Restart camera", retryMic: "Retry microphone",
        hide: "Hide", show: "Show", micOn: "Microphone on", micOff: "Microphone off",
        conversation: "Conversation", you: "You", assistant: "WorldOutLoud", emptyConversation: "Try asking: “What is in front of me?” or “Is the door open?”",
        cameraView: "Camera view (for supervisors)",
        previewNote: "Faces are covered before any image is shown, saved or analysed. The smooth preview is masked on this iPhone every frame; saved images use the server’s fuller redaction.",
        previewWaiting: "Waiting for the first privacy-protected image…",
        statusCamera: "Camera", statusMicrophone: "Microphone", statusAwareness: "Obstacles", statusPrivacy: "Face privacy",
        privacyOn: "Faces covered", privacyFailed: "Check failed: image not kept", privacyWaiting: "Waiting",
        live: "Live", off: "Off", startingShort: "Starting", listening: "Listening", muted: "Muted while busy", hearing: "Hearing speech", paused: "Paused",
        unavailable: "Unavailable", recording: "Recording", watching: "Watching", directionNeeded: "Only \"very close\": set camera direction",
        notWatching: "Not watching", alertsOff: "Alerts off", inView: "in view", limited: "Limited", limitedTitle: "Obstacle awareness limited",
        offlineLimited: "No connection to the laptop.", alertTitle: "Latest warning", noAlert: "No warning right now. No warning does not mean the way is clear.",
        memoryFrom: "From visual memory", memoryOthers: "Other signs", battery: "Running on battery: answers may be much slower. Plug in the charger.",
        awakeNote: "Keep the app open: if the phone locks or you switch apps, Live stops and what I remembered is deleted.",
        blackImage: "The camera image is black: it may be covered. Check the lens or choose another camera in Settings.",
        shortcuts: "With a keyboard: Option-A to ask (press again to send), Option-S to stop speaking, Option-R to repeat the last answer, Option-M for the microphone.",
        warningInterrupted: "A warning interrupted your question. Please ask again.", shortSound: "A very short sound was ignored. Ask a full question, or press Ask.",
        tooShort: "Recording was too short. Try again.", historicalNext: "Next question uses a stored view, not your current surroundings.",
        memoryTitle: "Visual memory", memoryIntro: "While Live is on, I remember signs and text automatically. You never need to press Save. Ask, for example: “What was written on the last door?”",
        memoryIdle: "Visual memory exists only during a live session and is deleted when you press Stop Live.",
        signs: "Text I remember", noSigns: "No sign or text remembered yet.", framesTitle: "Saved views", noFrames: "No views saved yet.",
        questions: "Questions and answers", noQuestions: "No questions yet.", search: "Search remembered text and objects",
        onDoor: "on a door", nearDoor: "near a door", askAbout: "Ask about this view", viewImage: "Show view",
        historicalNote: "Your next question uses this saved view, not your current surroundings.", useCurrent: "Use current view",
        savedView: "saved view", liveView: "live view", refresh: "Refresh",
        settingsTitle: "Settings", sLanguage: "Language", sSpeech: "Speech and sounds", sWarnings: "Obstacle warnings", sScreenReader: "Screen reader",
        sDisplay: "Display", sCamera: "Camera", sPrivacy: "Privacy and session", sConnection: "Connection", sAdvanced: "Developer tools",
        autoDetect: "Detect my spoken language automatically", speakAnswersToggle: "Speak answers aloud",
        speakAnswersHint: "Turn this off if you use a screen reader: answers, warnings and status are then announced by your screen reader instead of the app voice.",
        handsFreeToggle: "Hands-free listening", cuesToggle: "Short sounds when I start listening and when I heard you",
        alertsToggle: "Obstacle alerts", speakAlertsToggle: "Speak alerts (off: tone only)",
        directionLabel: "Where does the camera point?", directionAuto: "Automatic: a phone's back camera points where I walk",
        directionForward: "Where I walk (chest or hand, facing forward)", directionUnknown: "Not sure, or it moves around",
        directionHint: "Only when it points where you walk can I name obstacles in your way. Otherwise I only say when something is close. Automatic treats the back camera as pointing where you walk; the front camera is \"not sure\".",
        screenReaderToggle: "Screen-reader mode",
        screenReaderHint: "For VoiceOver users: the app voice stays silent and VoiceOver announces answers, warnings and status instead, so you never hear two voices at once. Warning tones still play.",
        theme: "Theme", themeSystem: "Match my device", themeLight: "Light", themeDark: "Dark",
        textSize: "Text size", textStandard: "Standard", textLarge: "Large", textXlarge: "Extra large",
        motion: "Reduce motion", motionHint: "Stops pulsing and moving effects (your device setting is always respected).",
        lowPower: "Low Power Mode",
        lowPowerHint: "Uses less battery and keeps the phone cooler: no smooth on-phone preview (the supervisor sees the computer’s face-protected images instead), and the camera runs at 960×540 and 24 frames per second instead of 1280×720 and 30. Obstacle warnings are checked just as often; questions, text memory and face privacy stay on. Small or distant text may be read less well.",
        cameraChoice: "Camera", backCamera: "Back camera", frontCamera: "Front camera", showPreview: "Show the camera view",
        testSound: "Test warning sound", cameraLiveOnly: "The warning-sound test is available while Live is on. A camera change applies at the next Start.",
        privacyText: "Camera images and spoken questions go only to the computer running WorldOutLoud, never to the internet. Faces are covered before any image is shown or kept. Saved views, text and answers are deleted when you press Stop Live, and after 15 minutes at most.",
        stopDelete: "Stop Live and delete this session", notLive: "No live session is running.",
        voiceChoice: "Voice", voiceAutomatic: "Automatic for the answer language",
        voiceLaptop: "Natural voice from the laptop (answers and warnings)",
        voiceQualityHint: "Automatic uses the most natural voice installed for each language. For a more human voice, download a free Enhanced or Premium voice for English, French and Arabic: iPhone Settings › Accessibility › Spoken Content › Voices. It works offline.",
        speechRate: "Speaking rate",
        languageSwitching: "Changing language…", languageChanged: "Language changed", languageFailed: "The language could not be changed, so I kept the previous one.",
        stoppedHidden: "Live stopped because the screen locked or you left the app. The session was deleted. Press Start Camera to continue.",
        diagnostics: "Diagnostics", diagnosticsLiveOnly: "Diagnostics appear while Live is on.",
        developerTools: "Other tools", developerText: "Earlier development tools: one-snapshot camera questions, local voice recording and the snapshot server address.",
        limitedReasons: ["dark": "Too dark for me to see.", "blur": "My view is blurry.", "motion_blur": "Moving too fast for me to see clearly.",
                         "plain": "I can only see a plain surface.", "bright": "The light is too bright for me to see.", "stalled": "No new camera images.",
                         "no_detector": "The obstacle detector is unavailable.", "off": "Obstacle alerts are off.",
                         "close_surface": "Something is very close to the camera; I can only see one surface."])

    static let fr = LiveText(
        navHome: "Accueil", navVoice: "Voix", navMemory: "Mémoire", navHelp: "Aide", navSettings: "Réglages",
        tagline: "Assistant visuel IA", greeting: "Bonjour !", greetingSub: "Comment puis-je vous aider ?", greetingLive: "Je suis avec vous.",
        badge: "Caméra + Voix", heroTitle: "Le monde, à voix haute",
        heroText: "Pointez la caméra, posez une question, et WorldOutLoud décrit ce qui vous entoure.",
        startCamera: "Démarrer la caméra", starting: "Démarrage…", stopLive: "Arrêter",
        startHint: "Démarre la caméra et le micro de cet iPhone. iOS demande d’abord l’autorisation.",
        pillReady: "Prêt", pillStarting: "Démarrage", pillLive: "En direct", pillStopping: "Arrêt", pillOffline: "Connexion perdue", pillPairing: "Non appairé", pillWarning: "Alerte",
        quick: "Accès rapide", qaVoice: "Poser une question", qaVoiceText: "Parlez et écoutez ce qui vous entoure.",
        qaMemory: "Mémoire visuelle", qaMemoryText: "Panneaux et textes repérés.", qaHelp: "Mode d’emploi", qaHelpText: "Bien démarrer et sécurité.",
        qaSettings: "Réglages", qaSettingsText: "Langue, voix et alertes.",
        languageLabel: "Langue",
        consent: "J’accepte d’envoyer les images de la caméra et mes questions orales à cet ordinateur. Les visages sont masqués avant tout affichage ou conservation. Certaines images, textes et réponses sont conservés jusqu’à 15 minutes et supprimés quand j’appuie sur Arrêter.",
        safety: "WorldOutLoud décrit ce que voit la caméra. Il ne peut pas confirmer qu’un passage est libre ou sûr et ne remplace ni la canne ni le chien guide.",
        safetyShort: "Pas une aide à la mobilité : gardez votre canne ou votre chien guide. L’absence d’alerte ne signifie pas que le passage est libre.",
        connectTitle: "Se connecter à l’ordinateur", connectText: "Saisissez l’adresse HTTPS affichée par l’ordinateur qui exécute WorldOutLoud, avec le port.",
        addressLabel: "Adresse de l’ordinateur (HTTPS)", testConnection: "Tester la connexion", reachable: "Ordinateur joignable. Saisissez le code à six chiffres qu’il affiche.",
        pairTitle: "Appairer ce téléphone", pairText: "Saisissez le code à six chiffres affiché sur l’ordinateur (terminal, ou Réglages › Utiliser votre téléphone).",
        pairCode: "Code d’appairage", pairButton: "Appairer", pairing: "Appairage…", paired: "Téléphone appairé. Vous pouvez démarrer la caméra.",
        pairRules: "Les codes durent 15 minutes et ne servent qu’une fois. Après cinq erreurs, attendez 30 secondes et demandez un nouveau code.",
        disconnect: "Déconnecter ce téléphone", cleanupPending: "La capture est arrêtée, mais l’ordinateur n’a pas encore confirmé la suppression.", retryCleanup: "Réessayer la suppression",
        voiceTitle: "Voix", voiceIdle: "Démarrez la caméra, puis parlez simplement. Je réponds à voix haute et je signale les obstacles que je vois.",
        speakingIn: "Langue parlée", autoDetected: "détectée automatiquement",
        ask: "Parler", send: "Envoyer la question", speakAgain: "Répéter", stopSpeaking: "Arrêter la voix", restartCamera: "Relancer la caméra", retryMic: "Réessayer le micro",
        hide: "Masquer", show: "Afficher", micOn: "Micro activé", micOff: "Micro coupé",
        conversation: "Conversation", you: "Vous", assistant: "WorldOutLoud", emptyConversation: "Essayez : « Qu’y a-t-il devant moi ? » ou « La porte est-elle ouverte ? »",
        cameraView: "Image de la caméra (pour l’accompagnant)",
        previewNote: "Les visages sont masqués avant tout affichage, enregistrement ou analyse. L’aperçu fluide est masqué sur cet iPhone à chaque image ; les images enregistrées utilisent le masquage complet du serveur.",
        previewWaiting: "En attente de la première image protégée…",
        statusCamera: "Caméra", statusMicrophone: "Micro", statusAwareness: "Obstacles", statusPrivacy: "Visages",
        privacyOn: "Masqués", privacyFailed: "Échec : image non conservée", privacyWaiting: "En attente",
        live: "En direct", off: "Arrêté", startingShort: "Démarrage", listening: "À l’écoute", muted: "En pause (occupé)", hearing: "Parole détectée", paused: "En pause",
        unavailable: "Indisponible", recording: "Enregistrement", watching: "Surveillance", directionNeeded: "Seulement « tout près » : réglez la direction",
        notWatching: "Inactif", alertsOff: "Alertes désactivées", inView: "en vue", limited: "Limité", limitedTitle: "Détection d’obstacles limitée",
        offlineLimited: "Pas de connexion à l’ordinateur.", alertTitle: "Dernière alerte", noAlert: "Aucune alerte pour le moment. L’absence d’alerte ne signifie pas que le passage est libre.",
        memoryFrom: "Depuis la mémoire visuelle", memoryOthers: "Autres panneaux", battery: "Sur batterie : les réponses peuvent être beaucoup plus lentes. Branchez le chargeur.",
        awakeNote: "Gardez l’application ouverte : si le téléphone se verrouille ou si vous changez d’application, le direct s’arrête et ce que j’ai mémorisé est effacé.",
        blackImage: "L’image de la caméra est noire : elle est peut-être couverte. Vérifiez l’objectif ou choisissez une autre caméra dans les Réglages.",
        shortcuts: "Avec un clavier : Option-A pour parler (de nouveau pour envoyer), Option-S pour arrêter la voix, Option-R pour répéter la dernière réponse, Option-M pour le micro.",
        warningInterrupted: "Une alerte a interrompu votre question. Reposez-la, s’il vous plaît.", shortSound: "Un son très court a été ignoré. Posez une question complète, ou appuyez sur Parler.",
        tooShort: "L’enregistrement était trop court. Réessayez.", historicalNext: "La prochaine question porte sur une vue enregistrée, pas sur ce qui vous entoure maintenant.",
        memoryTitle: "Mémoire visuelle", memoryIntro: "Pendant le direct, je mémorise automatiquement les panneaux et les textes. Inutile d’enregistrer. Demandez par exemple : « Qu’est-ce qui était écrit sur la dernière porte ? »",
        memoryIdle: "La mémoire visuelle n’existe que pendant une session en direct ; elle est effacée quand vous appuyez sur Arrêter.",
        signs: "Textes mémorisés", noSigns: "Aucun panneau ni texte mémorisé pour l’instant.", framesTitle: "Vues enregistrées", noFrames: "Aucune vue enregistrée.",
        questions: "Questions et réponses", noQuestions: "Aucune question pour l’instant.", search: "Rechercher dans les textes et objets mémorisés",
        onDoor: "sur une porte", nearDoor: "près d’une porte", askAbout: "Poser une question sur cette vue", viewImage: "Afficher la vue",
        historicalNote: "Votre prochaine question portera sur cette vue enregistrée, pas sur ce qui vous entoure maintenant.", useCurrent: "Utiliser la vue actuelle",
        savedView: "vue enregistrée", liveView: "vue en direct", refresh: "Actualiser",
        settingsTitle: "Réglages", sLanguage: "Langue", sSpeech: "Voix et sons", sWarnings: "Alertes d’obstacles", sScreenReader: "Lecteur d’écran",
        sDisplay: "Affichage", sCamera: "Caméra", sPrivacy: "Confidentialité et session", sConnection: "Connexion", sAdvanced: "Outils de développement",
        autoDetect: "Détecter automatiquement la langue parlée", speakAnswersToggle: "Lire les réponses à voix haute",
        speakAnswersHint: "Désactivez si vous utilisez un lecteur d’écran : réponses, alertes et état seront annoncés par votre lecteur d’écran au lieu de la voix de l’application.",
        handsFreeToggle: "Écoute mains libres", cuesToggle: "Petits sons quand j’écoute et quand je vous ai entendu",
        alertsToggle: "Alertes d’obstacles", speakAlertsToggle: "Énoncer les alertes (sinon : son seul)",
        directionLabel: "Où pointe la caméra ?", directionAuto: "Automatique : la caméra arrière d’un téléphone pointe là où je marche",
        directionForward: "Là où je marche (poitrine ou main, vers l’avant)", directionUnknown: "Je ne sais pas, ou elle bouge",
        directionHint: "Je ne peux nommer les obstacles sur votre chemin que si la caméra pointe là où vous marchez. Sinon, je dis seulement quand quelque chose est proche. En automatique, la caméra arrière est considérée comme pointant là où vous marchez ; la caméra avant est « je ne sais pas ».",
        screenReaderToggle: "Mode lecteur d’écran",
        screenReaderHint: "Pour VoiceOver : la voix de l’application se tait et VoiceOver annonce les réponses, les alertes et l’état, pour ne jamais entendre deux voix. Les sons d’alerte restent actifs.",
        theme: "Thème", themeSystem: "Comme mon appareil", themeLight: "Clair", themeDark: "Sombre",
        textSize: "Taille du texte", textStandard: "Normale", textLarge: "Grande", textXlarge: "Très grande",
        motion: "Réduire les animations", motionHint: "Arrête les effets de pulsation et de mouvement (le réglage de votre appareil est toujours respecté).",
        lowPower: "Mode économie d’énergie",
        lowPowerHint: "Consomme moins de batterie et chauffe moins le téléphone : pas d’aperçu fluide sur le téléphone (l’accompagnant voit les images protégées de l’ordinateur), et la caméra passe à 960×540 et 24 images par seconde au lieu de 1280×720 et 30. Les obstacles sont vérifiés aussi souvent ; questions, mémoire des textes et protection des visages restent actives. Les textes petits ou lointains peuvent être moins bien lus.",
        cameraChoice: "Caméra", backCamera: "Caméra arrière", frontCamera: "Caméra avant", showPreview: "Afficher l’image de la caméra",
        testSound: "Tester le son d’alerte", cameraLiveOnly: "Le test du son d’alerte est disponible pendant le direct. Un changement de caméra s’applique au prochain démarrage.",
        privacyText: "Les images et les questions orales vont uniquement à l’ordinateur qui exécute WorldOutLoud, jamais sur Internet. Les visages sont masqués avant tout affichage ou conservation. Les vues, textes et réponses sont effacés quand vous appuyez sur Arrêter, et au plus tard après 15 minutes.",
        stopDelete: "Arrêter et supprimer cette session", notLive: "Aucune session en direct.",
        voiceChoice: "Voix", voiceAutomatic: "Automatique selon la langue de la réponse",
        voiceLaptop: "Voix naturelle de l’ordinateur (réponses et alertes)",
        voiceQualityHint: "Automatique utilise la voix la plus naturelle installée pour chaque langue. Pour une voix plus humaine, téléchargez une voix gratuite « Améliorée » ou « Premium » pour l’anglais, le français et l’arabe : Réglages › Accessibilité › Contenu énoncé › Voix. Elle fonctionne hors ligne.",
        speechRate: "Débit de parole",
        languageSwitching: "Changement de langue…", languageChanged: "Langue modifiée", languageFailed: "La langue n’a pas pu être changée ; j’ai gardé la précédente.",
        stoppedHidden: "Le direct s’est arrêté parce que l’écran s’est verrouillé ou que vous avez quitté l’application. La session a été supprimée. Appuyez sur Démarrer la caméra pour continuer.",
        diagnostics: "Diagnostic", diagnosticsLiveOnly: "Le diagnostic apparaît pendant le direct.",
        developerTools: "Autres outils", developerText: "Outils de développement précédents : questions sur une seule image, enregistrement vocal local et adresse du serveur d’images.",
        limitedReasons: ["dark": "Trop sombre pour que je voie.", "blur": "Ma vue est floue.", "motion_blur": "Ça bouge trop vite pour que je voie bien.",
                         "plain": "Je ne vois qu’une surface unie.", "bright": "La lumière est trop forte, je ne vois rien.", "stalled": "Plus d’images de la caméra.",
                         "no_detector": "Le détecteur d’obstacles est indisponible.", "off": "Les alertes d’obstacles sont désactivées.",
                         "close_surface": "Quelque chose est tout près de la caméra ; je ne vois qu’une surface."])

    static let ar = LiveText(
        navHome: "الرئيسية", navVoice: "الصوت", navMemory: "الذاكرة", navHelp: "المساعدة", navSettings: "الإعدادات",
        tagline: "مساعد بصري بالذكاء الاصطناعي", greeting: "مرحبًا!", greetingSub: "كيف يمكنني مساعدتك اليوم؟", greetingLive: "أنا معك.",
        badge: "كاميرا + صوت", heroTitle: "العالم بصوت مسموع",
        heroText: "وجّه الكاميرا واطرح سؤالًا، وسيصف لك WorldOutLoud ما حولك.",
        startCamera: "تشغيل الكاميرا", starting: "جارٍ البدء…", stopLive: "إيقاف",
        startHint: "يشغّل الكاميرا والميكروفون على هذا الـiPhone. يطلب iOS الإذن أولًا.",
        pillReady: "جاهز", pillStarting: "يبدأ", pillLive: "مباشر", pillStopping: "يتوقف", pillOffline: "انقطع الاتصال", pillPairing: "غير مقترن", pillWarning: "تنبيه",
        quick: "إجراءات سريعة", qaVoice: "اطرح سؤالًا", qaVoiceText: "تحدّث واسمع ما حولك.",
        qaMemory: "الذاكرة البصرية", qaMemoryText: "اللافتات والنصوص التي لاحظتها.", qaHelp: "طريقة الاستخدام", qaHelpText: "البدء والسلامة.",
        qaSettings: "الإعدادات", qaSettingsText: "اللغة والصوت والتنبيهات.",
        languageLabel: "اللغة",
        consent: "أوافق على إرسال صور الكاميرا وأسئلتي الصوتية إلى هذا الحاسوب. تُغطّى الوجوه قبل عرض الصور أو حفظها. تُحفظ بعض الصور والنصوص والإجابات حتى 15 دقيقة وتُحذف عند الضغط على إيقاف.",
        safety: "يصف WorldOutLoud ما تراه الكاميرا. لا يمكنه تأكيد أن الطريق خالٍ أو آمن، ولا يغني عن العصا أو الكلب المرشد.",
        safetyShort: "ليس وسيلة تنقل: استمر في استخدام العصا أو الكلب المرشد. عدم وجود تنبيه لا يعني أن الطريق خالٍ.",
        connectTitle: "الاتصال بالحاسوب", connectText: "أدخل عنوان HTTPS الذي يظهره الحاسوب الذي يشغّل WorldOutLoud، مع رقم المنفذ.",
        addressLabel: "عنوان الحاسوب (HTTPS)", testConnection: "اختبار الاتصال", reachable: "الحاسوب متاح. أدخل الرمز المكوّن من ستة أرقام الظاهر عليه.",
        pairTitle: "اقرن هذا الهاتف", pairText: "أدخل الرمز المكوّن من ستة أرقام الظاهر على الحاسوب (في الطرفية، أو الإعدادات › استخدم هاتفك).",
        pairCode: "رمز الاقتران", pairButton: "اقتران", pairing: "جارٍ الاقتران…", paired: "تم اقتران الهاتف. يمكنك تشغيل الكاميرا.",
        pairRules: "تصلح الرموز 15 دقيقة ولمرة واحدة. بعد خمس محاولات خاطئة انتظر 30 ثانية واحصل على رمز جديد.",
        disconnect: "افصل هذا الهاتف", cleanupPending: "توقف التصوير، لكن الحاسوب لم يؤكد الحذف بعد.", retryCleanup: "أعد محاولة الحذف",
        voiceTitle: "الصوت", voiceIdle: "شغّل الكاميرا ثم تحدّث ببساطة. أجيبك بصوت مسموع وأنبهك إلى العوائق التي أراها.",
        speakingIn: "لغة الكلام", autoDetected: "تُكتشف تلقائيًا",
        ask: "اسأل", send: "إرسال السؤال", speakAgain: "أعد القراءة", stopSpeaking: "أوقف الكلام", restartCamera: "أعد تشغيل الكاميرا", retryMic: "أعد محاولة الميكروفون",
        hide: "إخفاء", show: "إظهار", micOn: "الميكروفون يعمل", micOff: "الميكروفون مغلق",
        conversation: "المحادثة", you: "أنت", assistant: "WorldOutLoud", emptyConversation: "جرّب أن تسأل: «ماذا أمامي؟» أو «هل الباب مفتوح؟»",
        cameraView: "صورة الكاميرا (للمرافق)",
        previewNote: "تُغطّى الوجوه قبل عرض أي صورة أو حفظها أو تحليلها. المعاينة السلسة تُغطّى على هذا الـiPhone في كل صورة، والصور المحفوظة تستخدم التغطية الكاملة على الخادم.",
        previewWaiting: "بانتظار أول صورة محمية…",
        statusCamera: "الكاميرا", statusMicrophone: "الميكروفون", statusAwareness: "العوائق", statusPrivacy: "خصوصية الوجوه",
        privacyOn: "الوجوه مغطاة", privacyFailed: "فشل الفحص: لم تُحفظ الصورة", privacyWaiting: "بالانتظار",
        live: "مباشر", off: "متوقف", startingShort: "يبدأ", listening: "يستمع", muted: "متوقف أثناء الانشغال", hearing: "يسمع كلامًا", paused: "متوقف مؤقتًا",
        unavailable: "غير متاح", recording: "تسجيل", watching: "يراقب", directionNeeded: "فقط «قريب جدًا»: حدّد اتجاه الكاميرا",
        notWatching: "لا يراقب", alertsOff: "التنبيهات متوقفة", inView: "في الصورة", limited: "محدود", limitedTitle: "كشف العوائق محدود",
        offlineLimited: "لا يوجد اتصال بالحاسوب.", alertTitle: "آخر تنبيه", noAlert: "لا يوجد تنبيه الآن. عدم وجود تنبيه لا يعني أن الطريق خالٍ.",
        memoryFrom: "من الذاكرة البصرية", memoryOthers: "لافتات أخرى", battery: "يعمل الحاسوب على البطارية: قد تتأخر الإجابات كثيرًا. صِل الشاحن.",
        awakeNote: "أبقِ التطبيق مفتوحًا: إذا قُفل الهاتف أو انتقلت إلى تطبيق آخر يتوقف البث المباشر وتُحذف الأشياء التي تذكرتها.",
        blackImage: "صورة الكاميرا سوداء: قد تكون مغطاة. تحقّق من العدسة أو اختر كاميرا أخرى من الإعدادات.",
        shortcuts: "بلوحة المفاتيح: Option-A للسؤال (ومرة أخرى للإرسال)، Option-S لإيقاف الكلام، Option-R لإعادة آخر إجابة، Option-M للميكروفون.",
        warningInterrupted: "قاطع تنبيهٌ سؤالك. أعد السؤال من فضلك.", shortSound: "تم تجاهل صوت قصير جدًا. اطرح سؤالًا كاملًا أو اضغط اسأل.",
        tooShort: "التسجيل قصير جدًا. حاول مرة أخرى.", historicalNext: "السؤال التالي يستخدم مشهدًا محفوظًا، لا ما حولك الآن.",
        memoryTitle: "الذاكرة البصرية", memoryIntro: "أثناء التشغيل المباشر أتذكر اللافتات والنصوص تلقائيًا، ولا حاجة إلى الحفظ. اسأل مثلًا: «ماذا كان مكتوبًا على الباب الأخير؟»",
        memoryIdle: "الذاكرة البصرية موجودة فقط أثناء الجلسة المباشرة وتُحذف عند الضغط على إيقاف.",
        signs: "نصوص أتذكرها", noSigns: "لم أتذكر أي لافتة أو نص بعد.", framesTitle: "مشاهد محفوظة", noFrames: "لا توجد مشاهد محفوظة بعد.",
        questions: "الأسئلة والإجابات", noQuestions: "لا توجد أسئلة بعد.", search: "ابحث في النصوص والأشياء المحفوظة",
        onDoor: "على باب", nearDoor: "قرب باب", askAbout: "اسأل عن هذا المشهد", viewImage: "اعرض المشهد",
        historicalNote: "سؤالك التالي سيستخدم هذا المشهد المحفوظ، لا ما حولك الآن.", useCurrent: "استخدم المشهد الحالي",
        savedView: "مشهد محفوظ", liveView: "مشهد مباشر", refresh: "تحديث",
        settingsTitle: "الإعدادات", sLanguage: "اللغة", sSpeech: "الكلام والأصوات", sWarnings: "تنبيهات العوائق", sScreenReader: "قارئ الشاشة",
        sDisplay: "العرض", sCamera: "الكاميرا", sPrivacy: "الخصوصية والجلسة", sConnection: "الاتصال", sAdvanced: "أدوات المطورين",
        autoDetect: "اكتشاف لغة الكلام تلقائيًا", speakAnswersToggle: "قراءة الإجابات بصوت عالٍ",
        speakAnswersHint: "أوقف هذا الخيار إذا كنت تستخدم قارئ شاشة: سيعلن قارئ الشاشة الإجابات والتنبيهات والحالة بدلًا من صوت التطبيق.",
        handsFreeToggle: "الاستماع التلقائي", cuesToggle: "أصوات قصيرة عندما أبدأ الاستماع وعندما أسمعك",
        alertsToggle: "تنبيهات العوائق", speakAlertsToggle: "نطق التنبيهات (وإلا نغمة فقط)",
        directionLabel: "إلى أين تتجه الكاميرا؟", directionAuto: "تلقائي: الكاميرا الخلفية للهاتف تتجه إلى حيث أمشي",
        directionForward: "إلى حيث أمشي (على الصدر أو في اليد، نحو الأمام)", directionUnknown: "لست متأكدًا، أو أنها تتحرك",
        directionHint: "لا أستطيع تسمية العوائق في طريقك إلا إذا كانت الكاميرا موجهة إلى حيث تمشي. وإلا أقول فقط عندما يكون شيء قريبًا. في الوضع التلقائي تُعتبر الكاميرا الخلفية موجّهة إلى حيث تمشي، أما الكاميرا الأمامية فتُعتبر «لست متأكدًا».",
        screenReaderToggle: "وضع قارئ الشاشة",
        screenReaderHint: "لمستخدمي VoiceOver: يصمت صوت التطبيق ويعلن VoiceOver الإجابات والتنبيهات والحالة، فلا تسمع صوتين معًا. تبقى نغمات التنبيه مفعّلة.",
        theme: "المظهر", themeSystem: "مثل جهازي", themeLight: "فاتح", themeDark: "داكن",
        textSize: "حجم النص", textStandard: "عادي", textLarge: "كبير", textXlarge: "كبير جدًا",
        motion: "تقليل الحركة", motionHint: "يوقف تأثيرات النبض والحركة (يُحترم إعداد جهازك دائمًا).",
        lowPower: "وضع توفير الطاقة",
        lowPowerHint: "يستهلك بطارية أقل ويُبقي الهاتف أبرد: لا توجد معاينة سلسة على الهاتف (يرى المرافق صور الحاسوب المحمية)، وتعمل الكاميرا بدقة 960×540 و24 إطارًا في الثانية بدل 1280×720 و30. يتم فحص العوائق بنفس التكرار؛ وتبقى الأسئلة وذاكرة النصوص وحماية الوجوه مفعّلة. قد تُقرأ النصوص الصغيرة أو البعيدة بدقة أقل.",
        cameraChoice: "الكاميرا", backCamera: "الكاميرا الخلفية", frontCamera: "الكاميرا الأمامية", showPreview: "إظهار صورة الكاميرا",
        testSound: "تجربة صوت التنبيه", cameraLiveOnly: "تجربة صوت التنبيه متاحة أثناء التشغيل المباشر. يُطبَّق تغيير الكاميرا عند التشغيل التالي.",
        privacyText: "تذهب صور الكاميرا والأسئلة الصوتية إلى الحاسوب الذي يشغّل WorldOutLoud فقط، ولا تذهب إلى الإنترنت أبدًا. تُغطّى الوجوه قبل عرض أي صورة أو حفظها. تُحذف المشاهد والنصوص والإجابات عند الضغط على إيقاف، وبعد 15 دقيقة على الأكثر.",
        stopDelete: "أوقف واحذف هذه الجلسة", notLive: "لا توجد جلسة مباشرة.",
        voiceChoice: "الصوت", voiceAutomatic: "تلقائي حسب لغة الإجابة",
        voiceLaptop: "صوت طبيعي من الحاسوب (للإجابات والتنبيهات)",
        voiceQualityHint: "يستخدم الوضع التلقائي أكثر صوت طبيعي مثبّت لكل لغة. لصوت أقرب إلى الإنسان، نزّل صوتًا مجانيًا «محسّنًا» أو «ممتازًا» للإنجليزية والفرنسية والعربية: الإعدادات › تسهيلات الاستخدام › المحتوى المنطوق › الأصوات. يعمل دون اتصال.",
        speechRate: "سرعة الكلام",
        languageSwitching: "جارٍ تغيير اللغة…", languageChanged: "تغيّرت اللغة", languageFailed: "تعذّر تغيير اللغة، لذلك احتفظت باللغة السابقة.",
        stoppedHidden: "توقف التشغيل المباشر لأن الشاشة قُفلت أو غادرت التطبيق. حُذفت الجلسة. اضغط تشغيل الكاميرا للمتابعة.",
        diagnostics: "التشخيص", diagnosticsLiveOnly: "يظهر التشخيص أثناء التشغيل المباشر.",
        developerTools: "أدوات أخرى", developerText: "أدوات تطوير سابقة: أسئلة عن صورة واحدة، وتسجيل صوتي محلي، وعنوان خادم الصور.",
        limitedReasons: ["dark": "المكان مظلم جدًا ولا أستطيع الرؤية.", "blur": "الرؤية غير واضحة.", "motion_blur": "الحركة سريعة جدًا ولا أرى بوضوح.",
                         "plain": "لا أرى سوى سطح أملس.", "bright": "الضوء قوي جدًا ولا أستطيع الرؤية.", "stalled": "لا توجد صور جديدة من الكاميرا.",
                         "no_detector": "كاشف العوائق غير متاح.", "off": "تنبيهات العوائق متوقفة.",
                         "close_surface": "يوجد شيء قريب جدًا من الكاميرا؛ لا أرى إلا سطحًا واحدًا."])
}

/// Help for blind and visually impaired users (web HelpView), adapted to the native app where the web text
/// describes browser steps. Each section has a heading for VoiceOver rotor navigation.
struct HelpSection: Identifiable, Sendable { let id: String; let title: String; let body: [String] }
enum LiveHelp {
    static func title(_ l: UILanguage) -> String { l.text.navHelp }
    static func intro(_ l: UILanguage) -> String {
        switch l {
        case .en: "Each section below starts with a heading. With VoiceOver, use the rotor to move by heading."
        case .fr: "Chaque partie commence par un titre. Avec VoiceOver, utilisez le rotor pour naviguer par titres."
        case .ar: "يبدأ كل قسم بعنوان. مع VoiceOver استخدم الدوّار للتنقل بين العناوين."
        }
    }
    static func sections(_ l: UILanguage) -> [HelpSection] {
        switch l {
        case .en: return [
            HelpSection(id: "what", title: "What WorldOutLoud does", body: [
                "WorldOutLoud uses your camera to describe what is in front of you, read signs and text, and warn you about some obstacles. You talk to it and it answers out loud.",
                "All the AI runs on the computer you connect to, not on the internet."]),
            HelpSection(id: "start", title: "Starting the camera and voice", body: [
                "On the Home screen, pair the phone once, tick the agreement, then press Start Camera. iOS asks for the camera, then the microphone: allow both.",
                "You hear “I’m listening. Ask me anything.” when it is ready. Stop Live, at the top of the screen, turns the camera and microphone off and deletes the session.",
                "Live stops by itself if the screen locks or you switch to another app. Press Start Camera again when you come back."]),
            HelpSection(id: "ask", title: "Asking questions", body: [
                "Just talk. A short pause sends your question. A soft tone means I heard you; another tone means I am listening again.",
                "Try: “What is in front of me?”, “Read the sign”, “Is there a door?”, “What colour is it?”. You can ask follow-up questions about the same thing.",
                "You can also press Ask, speak, then press Send question. Speak again repeats the last answer; Stop speaking interrupts it.",
                "The microphone button turns listening off completely; the camera keeps watching for obstacles.",
                "With a keyboard: Option-A asks (press again to send), Option-S stops speaking, Option-R repeats the last answer, Option-M switches the microphone."]),
            HelpSection(id: "warnings", title: "Automatic obstacle warnings", body: [
                "While Live is on, I check the camera view about twice a second. When something seems to be in your way, you hear a short two-tone sound, feel a vibration, and hear a brief warning, such as “Chair ahead, close”.",
                "Warnings interrupt other speech only when urgent. I never talk over your question: a warning waits until you finish, unless it is urgent.",
                "Hold the phone with the back camera facing where you walk: I then name obstacles in your way, and warn about a wall, door or anything you are getting close to. With the front camera (or if you choose “Not sure” in Settings) I only say that something is close.",
                "If the view is too dark or stops updating, I tell you that I cannot warn you. If something fills the whole view right after you moved toward it, I say that something is close.",
                "To save battery and keep the phone cool, turn on Low Power Mode in Settings. Warnings, questions and text memory keep working."]),
            HelpSection(id: "memory", title: "Text memory", body: [
                "I remember signs, room numbers and other text automatically while Live is on. You never need to press Save.",
                "Ask: “What was written on the last door?”, “What room number did we pass?”. If I did not see it, I say so instead of guessing.",
                "The Memory screen lists the remembered text for a sighted helper. Everything is deleted when you press Stop Live."]),
            HelpSection(id: "language", title: "Changing language", body: [
                "Choose English, Français or العربية in Settings or on the Home screen. Speak in the language you chose: I listen and answer in it.",
                "Changing language during Live takes a moment. Anything I was about to say in the old language is cancelled, then I say “I’m listening” in the new language."]),
            HelpSection(id: "permissions", title: "Camera and microphone permissions", body: [
                "If you refused permission, open the iPhone Settings app, then WorldOutLoud, and allow Camera, Microphone and Local Network.",
                "A refused microphone does not stop Live: the camera keeps watching for obstacles, and you can turn the microphone on after allowing it."]),
            HelpSection(id: "phone", title: "Connecting the phone", body: [
                "The computer must be started with phone access, and both devices must be on the same Wi-Fi.",
                "On Home, enter the HTTPS address printed by the computer, press Test Connection, then enter the six-digit pairing code shown on the computer.",
                "First time only, the iPhone must trust the computer’s certificate: install it, then open Settings, General, About, Certificate Trust Settings, and turn on full trust.",
                "Keep the app open while walking: the camera stops when the screen locks."]),
            HelpSection(id: "safety", title: "Limitations and safe use", body: [
                "WorldOutLoud is a helper, not a mobility aid. Keep using your cane or guide dog.",
                "No warning does not mean the way is clear. I cannot see steps, curbs, holes or drop-offs, and I cannot measure distance.",
                "I never say whether something is safe, and I do not recognise people or faces. Faces are covered before any image is shown or kept.",
                "Answers can be wrong. Check anything important with another person or method."]),
        ]
        case .fr: return [
            HelpSection(id: "what", title: "À quoi sert WorldOutLoud", body: [
                "WorldOutLoud utilise la caméra pour décrire ce qui est devant vous, lire les panneaux et les textes, et signaler certains obstacles. Vous lui parlez et il répond à voix haute.",
                "Toute l’IA fonctionne sur l’ordinateur auquel vous êtes connecté, pas sur Internet."]),
            HelpSection(id: "start", title: "Démarrer la caméra et la voix", body: [
                "Sur l’écran d’accueil, appairez une fois le téléphone, cochez l’accord, puis appuyez sur Démarrer la caméra. iOS demande la caméra puis le micro : autorisez les deux.",
                "Vous entendez « Je vous écoute » quand tout est prêt. Le bouton Arrêter, en haut de l’écran, coupe la caméra et le micro et supprime la session.",
                "Le direct s’arrête si l’écran se verrouille ou si vous changez d’application. Appuyez de nouveau sur Démarrer la caméra en revenant."]),
            HelpSection(id: "ask", title: "Poser des questions", body: [
                "Parlez simplement. Une courte pause envoie la question. Un petit son signifie que je vous ai entendu ; un autre que j’écoute de nouveau.",
                "Essayez : « Qu’y a-t-il devant moi ? », « Lis le panneau », « Y a-t-il une porte ? », « De quelle couleur est-il ? ». Vous pouvez poser des questions de suite sur la même chose.",
                "Vous pouvez aussi appuyer sur Parler, dire la question, puis appuyer sur Envoyer. Répéter relit la dernière réponse ; Arrêter la voix l’interrompt.",
                "Le bouton du micro coupe complètement l’écoute ; la caméra continue de surveiller les obstacles.",
                "Avec un clavier : Option-A pour parler (de nouveau pour envoyer), Option-S pour arrêter la voix, Option-R pour répéter, Option-M pour le micro."]),
            HelpSection(id: "warnings", title: "Alertes automatiques d’obstacles", body: [
                "Pendant le direct, j’analyse l’image environ deux fois par seconde. Quand quelque chose semble sur votre chemin, vous entendez un son à deux notes, sentez une vibration, puis une courte alerte, par exemple « Chaise devant, proche ».",
                "Les alertes n’interrompent les autres messages que si elles sont urgentes. Je ne parle jamais par-dessus votre question : l’alerte attend la fin, sauf urgence.",
                "Tenez le téléphone caméra arrière vers l’endroit où vous marchez : je nomme alors les obstacles sur votre chemin et je signale un mur, une porte ou tout ce dont vous vous approchez. Avec la caméra avant (ou si vous choisissez « Je ne sais pas » dans les Réglages), je dis seulement que quelque chose est proche.",
                "Si l’image est trop sombre ou ne se met plus à jour, je vous dis que je ne peux pas vous alerter. Si quelque chose remplit toute la vue juste après que vous vous en êtes approché, je dis que quelque chose est proche.",
                "Pour économiser la batterie et garder le téléphone frais, activez le mode économie d’énergie dans les Réglages. Les alertes, les questions et la mémoire des textes continuent de fonctionner."]),
            HelpSection(id: "memory", title: "Mémoire des textes", body: [
                "Je mémorise automatiquement les panneaux, numéros de salle et autres textes pendant le direct. Inutile d’enregistrer.",
                "Demandez : « Qu’est-ce qui était écrit sur la dernière porte ? », « Quel numéro de salle avons-nous passé ? ». Si je ne l’ai pas vu, je le dis au lieu de deviner.",
                "L’écran Mémoire liste les textes retenus pour un accompagnant voyant. Tout est effacé quand vous appuyez sur Arrêter."]),
            HelpSection(id: "language", title: "Changer de langue", body: [
                "Choisissez English, Français ou العربية dans les Réglages ou sur l’écran d’accueil. Parlez dans la langue choisie : j’écoute et je réponds dans cette langue.",
                "Changer de langue pendant le direct prend un instant. Ce que j’allais dire dans l’ancienne langue est annulé, puis je dis « Je vous écoute » dans la nouvelle."]),
            HelpSection(id: "permissions", title: "Autorisations caméra et micro", body: [
                "Si vous avez refusé, ouvrez l’app Réglages de l’iPhone, puis WorldOutLoud, et autorisez Caméra, Micro et Réseau local.",
                "Un micro refusé n’empêche pas le direct : la caméra continue de surveiller les obstacles, et vous pouvez activer le micro après l’avoir autorisé."]),
            HelpSection(id: "phone", title: "Connecter le téléphone", body: [
                "L’ordinateur doit être lancé avec l’accès téléphone et les deux appareils doivent être sur le même Wi-Fi.",
                "Sur l’Accueil, saisissez l’adresse HTTPS affichée par l’ordinateur, appuyez sur Tester la connexion, puis saisissez le code d’appairage à six chiffres.",
                "La première fois, l’iPhone doit approuver le certificat de l’ordinateur : installez-le, puis ouvrez Réglages, Général, Informations, Réglages des certificats, et activez la confiance totale.",
                "Gardez l’application ouverte en marchant : la caméra s’arrête quand l’écran se verrouille."]),
            HelpSection(id: "safety", title: "Limites et sécurité", body: [
                "WorldOutLoud est une aide, pas une aide à la mobilité. Gardez votre canne ou votre chien guide.",
                "L’absence d’alerte ne signifie pas que le passage est libre. Je ne vois ni marches, ni trottoirs, ni trous, ni dénivelés, et je ne mesure pas les distances.",
                "Je ne dis jamais si quelque chose est sûr, et je ne reconnais ni les personnes ni les visages. Les visages sont masqués avant tout affichage ou conservation.",
                "Les réponses peuvent être fausses. Vérifiez tout ce qui est important autrement."]),
        ]
        case .ar: return [
            HelpSection(id: "what", title: "ماذا يفعل WorldOutLoud", body: [
                "يستخدم WorldOutLoud الكاميرا ليصف ما أمامك، ويقرأ اللافتات والنصوص، وينبهك إلى بعض العوائق. تتحدث إليه فيجيبك بصوت مسموع.",
                "يعمل الذكاء الاصطناعي كله على الحاسوب الذي تتصل به، وليس على الإنترنت."]),
            HelpSection(id: "start", title: "تشغيل الكاميرا والصوت", body: [
                "في الشاشة الرئيسية، اقرن الهاتف مرة واحدة، وعلّم مربع الموافقة، ثم اضغط تشغيل الكاميرا. يطلب iOS إذن الكاميرا ثم الميكروفون: اسمح بهما.",
                "تسمع «أنا أستمع إليك» عندما يكون جاهزًا. زر إيقاف في أعلى الشاشة يطفئ الكاميرا والميكروفون ويحذف الجلسة.",
                "يتوقف التشغيل تلقائيًا إذا قُفلت الشاشة أو انتقلت إلى تطبيق آخر. اضغط تشغيل الكاميرا من جديد عند العودة."]),
            HelpSection(id: "ask", title: "طرح الأسئلة", body: [
                "تحدّث فقط. توقف قصير يرسل سؤالك. نغمة خفيفة تعني أنني سمعتك، ونغمة أخرى تعني أنني أستمع من جديد.",
                "جرّب: «ماذا أمامي؟»، «اقرأ اللافتة»، «هل يوجد باب؟»، «ما لونه؟». يمكنك طرح أسئلة متابعة عن الشيء نفسه.",
                "يمكنك أيضًا الضغط على اسأل، ثم التحدث، ثم الضغط على إرسال السؤال. أعد القراءة يكرر آخر إجابة، وأوقف الكلام يقطعها.",
                "زر الميكروفون يوقف الاستماع تمامًا، وتستمر الكاميرا في مراقبة العوائق.",
                "بلوحة المفاتيح: Option-A للسؤال (ومرة أخرى للإرسال)، Option-S لإيقاف الكلام، Option-R لإعادة آخر إجابة، Option-M للميكروفون."]),
            HelpSection(id: "warnings", title: "تنبيهات العوائق التلقائية", body: [
                "أثناء التشغيل أفحص صورة الكاميرا نحو مرتين في الثانية. عندما يبدو شيء في طريقك تسمع نغمة من نوتتين وتشعر باهتزاز ثم تنبيهًا قصيرًا مثل «كرسي أمامك، قريب».",
                "لا تقطع التنبيهات الكلام الآخر إلا إذا كانت عاجلة. لا أتكلم أبدًا أثناء سؤالك: ينتظر التنبيه حتى تنتهي، إلا إذا كان عاجلًا.",
                "أمسك الهاتف والكاميرا الخلفية موجهة إلى حيث تمشي: عندها أسمّي العوائق في طريقك وأنبهك إلى جدار أو باب أو أي شيء تقترب منه. مع الكاميرا الأمامية (أو إذا اخترت «لست متأكدًا» في الإعدادات) أقول فقط إن شيئًا قريب.",
                "إذا كانت الصورة مظلمة جدًا أو توقفت عن التحديث، أخبرك أنني لا أستطيع تنبيهك. وإذا ملأ شيء الصورة كلها بعد أن اقتربت منه، أقول إن شيئًا قريب.",
                "لتوفير البطارية وإبقاء الهاتف باردًا، فعّل وضع توفير الطاقة في الإعدادات. تبقى التنبيهات والأسئلة وذاكرة النصوص تعمل."]),
            HelpSection(id: "memory", title: "ذاكرة النصوص", body: [
                "أتذكر اللافتات وأرقام الغرف والنصوص الأخرى تلقائيًا أثناء التشغيل، ولا حاجة إلى الحفظ.",
                "اسأل: «ماذا كان مكتوبًا على الباب الأخير؟»، «ما رقم الغرفة التي مررنا بها؟». إذا لم أره أقول ذلك بدل التخمين.",
                "تعرض شاشة الذاكرة النصوص المحفوظة لمرافق مبصر. يُحذف كل شيء عند الضغط على إيقاف."]),
            HelpSection(id: "language", title: "تغيير اللغة", body: [
                "اختر English أو Français أو العربية من الإعدادات أو من الشاشة الرئيسية. تحدّث باللغة التي اخترتها فأستمع وأجيب بها.",
                "تغيير اللغة أثناء التشغيل يستغرق لحظة. يُلغى ما كنت سأقوله باللغة السابقة، ثم أقول «أنا أستمع إليك» باللغة الجديدة."]),
            HelpSection(id: "permissions", title: "أذونات الكاميرا والميكروفون", body: [
                "إذا رفضت الإذن، افتح تطبيق الإعدادات في iPhone ثم WorldOutLoud، واسمح بالكاميرا والميكروفون والشبكة المحلية.",
                "رفض الميكروفون لا يوقف التشغيل المباشر: تستمر الكاميرا في مراقبة العوائق، ويمكنك تشغيل الميكروفون بعد السماح به."]),
            HelpSection(id: "phone", title: "توصيل الهاتف", body: [
                "يجب تشغيل الحاسوب مع وصول الهاتف، ويجب أن يكون الجهازان على شبكة Wi-Fi نفسها.",
                "في الشاشة الرئيسية أدخل عنوان HTTPS الذي يظهره الحاسوب، واضغط اختبار الاتصال، ثم أدخل رمز الاقتران المكوّن من ستة أرقام.",
                "في المرة الأولى فقط يجب أن يثق الـiPhone بشهادة الحاسوب: ثبّتها ثم افتح الإعدادات › عام › حول › إعدادات الثقة بالشهادات وفعّل الثقة الكاملة.",
                "أبقِ التطبيق مفتوحًا أثناء المشي: تتوقف الكاميرا عند قفل الشاشة."]),
            HelpSection(id: "safety", title: "الحدود والاستخدام الآمن", body: [
                "WorldOutLoud مساعد وليس وسيلة تنقل. استمر في استخدام العصا أو الكلب المرشد.",
                "عدم وجود تنبيه لا يعني أن الطريق خالٍ. لا أرى الدرجات ولا حواف الأرصفة ولا الحفر، ولا أستطيع قياس المسافة.",
                "لا أقول أبدًا إن شيئًا آمن، ولا أتعرف على الأشخاص أو الوجوه. تُغطّى الوجوه قبل عرض أي صورة أو حفظها.",
                "قد تكون الإجابات خاطئة. تحقّق من أي أمر مهم بطريقة أخرى."]),
        ]
        }
    }
    static func contents(_ l: UILanguage) -> String { switch l { case .en: "On this page"; case .fr: "Sur cette page"; case .ar: "في هذه الصفحة" } }
}
