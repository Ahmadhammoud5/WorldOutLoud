import type { UiLanguage } from '../i18n';

/** Help for blind and visually impaired users: short sections, headings for screen-reader navigation. */
type Section = { id: string; title: string; body: string[] };
const HELP: Record<UiLanguage, { title: string; intro: string; contents: string; sections: Section[] }> = {
  en: {
    title: 'Help', contents: 'On this page',
    intro: 'Each section below starts with a heading. With a screen reader, move by heading to jump between them.',
    sections: [
      { id: 'what', title: 'What WorldOutLoud does', body: [
        'WorldOutLoud uses your camera to describe what is in front of you, read signs and text, and warn you about some obstacles. You talk to it and it answers out loud.',
        'All the AI runs on the laptop you connect to, not on the internet.'] },
      { id: 'start', title: 'Starting the camera and voice', body: [
        'On the Home screen, tick the agreement box, then press Start Camera. Your browser asks for the camera, then the microphone: allow both.',
        'You hear “I’m listening. Ask me anything.” when it is ready. Stop Live, at the top of the screen, turns the camera and microphone off and deletes the session.',
        'Live stops by itself if the screen locks or you switch to another app. Press Start Camera again when you come back.'] },
      { id: 'ask', title: 'Asking questions', body: [
        'Just talk. A short pause sends your question. A soft tone means I heard you; another tone means I am listening again.',
        'Try: “What is in front of me?”, “Read the sign”, “Is there a door?”, “What colour is it?”. You can ask follow-up questions about the same thing.',
        'You can also press Ask, speak, then press Send question. Speak again repeats the last answer; Stop speaking interrupts it.',
        'On a keyboard: Alt+A asks (press again to send), Alt+S stops speaking, Alt+R repeats the last answer.'] },
      { id: 'warnings', title: 'Automatic obstacle warnings', body: [
        'While Live is on, I check the camera view about twice a second. When something seems to be in your way, you hear a short two-tone sound and a brief warning, such as “Chair ahead, close”.',
        'Warnings interrupt other speech only when urgent. I never talk over your question: a warning waits until you finish, unless it is urgent.',
        'On a phone, hold it with the back camera facing where you walk: I then name obstacles in your way, and warn about a wall, door or anything you are getting close to. With a laptop camera (or if you choose “Not sure” in Settings) I only say that something is close.',
        'If the view is too dark or stops updating, I tell you that I cannot warn you. If something fills the whole view right after you moved toward it, I say that something is close.',
        'To save battery and keep the phone cool, turn on Low Power Mode in Settings. Warnings, questions and text memory keep working.'] },
      { id: 'memory', title: 'Text memory', body: [
        'I remember signs, room numbers and other text automatically while Live is on. You never need to press Save.',
        'Ask: “What was written on the last door?”, “What room number did we pass?”. If I did not see it, I say so instead of guessing.',
        'The Memory screen lists the remembered text for a sighted helper. Everything is deleted when you press Stop Live.'] },
      { id: 'language', title: 'Changing language', body: [
        'Choose English, Français or العربية in Settings, or in the language buttons. Speak in the language you chose: I listen and answer in it.',
        'Changing language during Live takes a moment. Anything I was about to say in the old language is cancelled, then I say “I’m listening” in the new language.'] },
      { id: 'permissions', title: 'Camera and microphone permissions', body: [
        'If you refused permission: on iPhone, open Settings, then Safari, then Camera and Microphone, and choose Ask or Allow. On Android Chrome, open the site settings from the address bar. On a computer, use the camera icon in the address bar.',
        'The browser only allows the camera on a secure page. If you see a certificate warning, ask your helper to install the laptop certificate (next section).'] },
      { id: 'phone', title: 'Using a phone', body: [
        'The laptop must be started with phone access (start-worldoutloud.ps1 -Lan), and both devices must be on the same Wi-Fi.',
        'Open the address shown by the laptop, for example https://192.168.1.20:8443/dashboard/, then enter the six-digit pairing code shown on the laptop.',
        'First time only, the phone must trust the laptop certificate. iPhone: download it from the link on the pairing screen, open Settings, General, VPN and Device Management, install it, then Settings, General, About, Certificate Trust Settings, and turn on full trust. Android: Settings, Security, Install a certificate, CA certificate.',
        'Keep the screen on while walking: phones stop the camera when the screen locks.'] },
      { id: 'safety', title: 'Limitations and safe use', body: [
        'WorldOutLoud is a helper, not a mobility aid. Keep using your cane or guide dog.',
        'No warning does not mean the way is clear. I cannot see steps, curbs, holes or drop-offs, and I cannot measure distance.',
        'I never say whether something is safe, and I do not recognise people or faces. Faces are covered before any image is shown or kept.',
        'Answers can be wrong. Check anything important with another person or method.'] },
    ],
  },
  fr: {
    title: 'Aide', contents: 'Sur cette page',
    intro: 'Chaque partie commence par un titre. Avec un lecteur d’écran, naviguez par titres pour passer de l’une à l’autre.',
    sections: [
      { id: 'what', title: 'À quoi sert WorldOutLoud', body: [
        'WorldOutLoud utilise la caméra pour décrire ce qui est devant vous, lire les panneaux et les textes, et signaler certains obstacles. Vous lui parlez et il répond à voix haute.',
        'Toute l’IA fonctionne sur l’ordinateur auquel vous êtes connecté, pas sur Internet.'] },
      { id: 'start', title: 'Démarrer la caméra et la voix', body: [
        'Sur l’écran d’accueil, cochez la case d’accord, puis appuyez sur Démarrer la caméra. Le navigateur demande la caméra puis le micro : autorisez les deux.',
        'Vous entendez « Je vous écoute » quand tout est prêt. Le bouton Arrêter, en haut de l’écran, coupe la caméra et le micro et supprime la session.',
        'Le direct s’arrête si l’écran se verrouille ou si vous changez d’application. Appuyez de nouveau sur Démarrer la caméra en revenant.'] },
      { id: 'ask', title: 'Poser des questions', body: [
        'Parlez simplement. Une courte pause envoie la question. Un petit son signifie que je vous ai entendu ; un autre que j’écoute de nouveau.',
        'Essayez : « Qu’y a-t-il devant moi ? », « Lis le panneau », « Y a-t-il une porte ? », « De quelle couleur est-il ? ». Vous pouvez poser des questions de suite sur la même chose.',
        'Vous pouvez aussi appuyer sur Parler, dire la question, puis appuyer sur Envoyer. Répéter relit la dernière réponse ; Arrêter la voix l’interrompt.',
        'Au clavier : Alt+A pour parler (de nouveau pour envoyer), Alt+S pour arrêter la voix, Alt+R pour répéter.'] },
      { id: 'warnings', title: 'Alertes automatiques d’obstacles', body: [
        'Pendant le direct, j’analyse l’image environ deux fois par seconde. Quand quelque chose semble sur votre chemin, vous entendez un son à deux notes puis une courte alerte, par exemple « Chaise devant, proche ».',
        'Les alertes n’interrompent les autres messages que si elles sont urgentes. Je ne parle jamais par-dessus votre question : l’alerte attend la fin, sauf urgence.',
        'Sur un téléphone, tenez-le caméra arrière vers l’endroit où vous marchez : je nomme alors les obstacles sur votre chemin et je signale un mur, une porte ou tout ce dont vous vous approchez. Avec une caméra d’ordinateur (ou si vous choisissez « Je ne sais pas » dans les Réglages), je dis seulement que quelque chose est proche.',
        'Si l’image est trop sombre ou ne se met plus à jour, je vous dis que je ne peux pas vous alerter. Si quelque chose remplit toute la vue juste après que vous vous en êtes approché, je dis que quelque chose est proche.',
        'Pour économiser la batterie et garder le téléphone frais, activez le mode économie d’énergie dans les Réglages. Les alertes, les questions et la mémoire des textes continuent de fonctionner.'] },
      { id: 'memory', title: 'Mémoire des textes', body: [
        'Je mémorise automatiquement les panneaux, numéros de salle et autres textes pendant le direct. Inutile d’enregistrer.',
        'Demandez : « Qu’est-ce qui était écrit sur la dernière porte ? », « Quel numéro de salle avons-nous passé ? ». Si je ne l’ai pas vu, je le dis au lieu de deviner.',
        'L’écran Mémoire liste les textes retenus pour un accompagnant voyant. Tout est effacé quand vous appuyez sur Arrêter.'] },
      { id: 'language', title: 'Changer de langue', body: [
        'Choisissez English, Français ou العربية dans les Réglages ou les boutons de langue. Parlez dans la langue choisie : j’écoute et je réponds dans cette langue.',
        'Changer de langue pendant le direct prend un instant. Ce que j’allais dire dans l’ancienne langue est annulé, puis je dis « Je vous écoute » dans la nouvelle.'] },
      { id: 'permissions', title: 'Autorisations caméra et micro', body: [
        'Si vous avez refusé : sur iPhone, ouvrez Réglages, Safari, puis Caméra et Micro, et choisissez Demander ou Autoriser. Sur Android Chrome, ouvrez les paramètres du site depuis la barre d’adresse. Sur ordinateur, utilisez l’icône caméra de la barre d’adresse.',
        'Le navigateur n’autorise la caméra que sur une page sécurisée. En cas d’avertissement de certificat, demandez à votre accompagnant d’installer le certificat de l’ordinateur (partie suivante).'] },
      { id: 'phone', title: 'Utiliser un téléphone', body: [
        'L’ordinateur doit être lancé avec l’accès téléphone (start-worldoutloud.ps1 -Lan) et les deux appareils doivent être sur le même Wi-Fi.',
        'Ouvrez l’adresse affichée par l’ordinateur, par exemple https://192.168.1.20:8443/dashboard/, puis saisissez le code d’appairage à six chiffres.',
        'La première fois, le téléphone doit approuver le certificat de l’ordinateur. iPhone : téléchargez-le depuis le lien de l’écran d’appairage, ouvrez Réglages, Général, VPN et gestion de l’appareil, installez-le, puis Réglages, Général, Informations, Réglages des certificats, et activez la confiance totale. Android : Paramètres, Sécurité, Installer un certificat, Certificat CA.',
        'Gardez l’écran allumé en marchant : les téléphones arrêtent la caméra quand l’écran se verrouille.'] },
      { id: 'safety', title: 'Limites et sécurité', body: [
        'WorldOutLoud est une aide, pas une aide à la mobilité. Gardez votre canne ou votre chien guide.',
        'L’absence d’alerte ne signifie pas que le passage est libre. Je ne vois ni marches, ni trottoirs, ni trous, ni dénivelés, et je ne mesure pas les distances.',
        'Je ne dis jamais si quelque chose est sûr, et je ne reconnais ni les personnes ni les visages. Les visages sont masqués avant tout affichage ou conservation.',
        'Les réponses peuvent être fausses. Vérifiez tout ce qui est important autrement.'] },
    ],
  },
  ar: {
    title: 'المساعدة', contents: 'في هذه الصفحة',
    intro: 'يبدأ كل قسم بعنوان. مع قارئ الشاشة، تنقّل بين العناوين للانتقال بين الأقسام.',
    sections: [
      { id: 'what', title: 'ماذا يفعل WorldOutLoud', body: [
        'يستخدم WorldOutLoud الكاميرا ليصف ما أمامك، ويقرأ اللافتات والنصوص، وينبهك إلى بعض العوائق. تتحدث إليه فيجيبك بصوت مسموع.',
        'يعمل الذكاء الاصطناعي كله على الحاسوب الذي تتصل به، وليس على الإنترنت.'] },
      { id: 'start', title: 'تشغيل الكاميرا والصوت', body: [
        'في الشاشة الرئيسية، علّم مربع الموافقة ثم اضغط تشغيل الكاميرا. يطلب المتصفح إذن الكاميرا ثم الميكروفون: اسمح بهما.',
        'تسمع «أنا أستمع إليك» عندما يكون جاهزًا. زر إيقاف في أعلى الشاشة يطفئ الكاميرا والميكروفون ويحذف الجلسة.',
        'يتوقف التشغيل تلقائيًا إذا قُفلت الشاشة أو انتقلت إلى تطبيق آخر. اضغط تشغيل الكاميرا من جديد عند العودة.'] },
      { id: 'ask', title: 'طرح الأسئلة', body: [
        'تحدّث فقط. توقف قصير يرسل سؤالك. نغمة خفيفة تعني أنني سمعتك، ونغمة أخرى تعني أنني أستمع من جديد.',
        'جرّب: «ماذا أمامي؟»، «اقرأ اللافتة»، «هل يوجد باب؟»، «ما لونه؟». يمكنك طرح أسئلة متابعة عن الشيء نفسه.',
        'يمكنك أيضًا الضغط على اسأل، ثم التحدث، ثم الضغط على إرسال السؤال. أعد القراءة يكرر آخر إجابة، وأوقف الكلام يقطعها.',
        'بلوحة المفاتيح: Alt+A للسؤال (ومرة أخرى للإرسال)، Alt+S لإيقاف الكلام، Alt+R لإعادة آخر إجابة.'] },
      { id: 'warnings', title: 'تنبيهات العوائق التلقائية', body: [
        'أثناء التشغيل أفحص صورة الكاميرا نحو مرتين في الثانية. عندما يبدو شيء في طريقك تسمع نغمة من نوتتين ثم تنبيهًا قصيرًا مثل «كرسي أمامك، قريب».',
        'لا تقطع التنبيهات الكلام الآخر إلا إذا كانت عاجلة. لا أتكلم أبدًا أثناء سؤالك: ينتظر التنبيه حتى تنتهي، إلا إذا كان عاجلًا.',
        'على الهاتف، أمسكه والكاميرا الخلفية موجهة إلى حيث تمشي: عندها أسمّي العوائق في طريقك وأنبهك إلى جدار أو باب أو أي شيء تقترب منه. مع كاميرا الحاسوب (أو إذا اخترت «لست متأكدًا» في الإعدادات) أقول فقط إن شيئًا قريب.',
        'إذا كانت الصورة مظلمة جدًا أو توقفت عن التحديث، أخبرك أنني لا أستطيع تنبيهك. وإذا ملأ شيء الصورة كلها بعد أن اقتربت منه، أقول إن شيئًا قريب.',
        'لتوفير البطارية وإبقاء الهاتف باردًا، فعّل وضع توفير الطاقة في الإعدادات. تبقى التنبيهات والأسئلة وذاكرة النصوص تعمل.'] },
      { id: 'memory', title: 'ذاكرة النصوص', body: [
        'أتذكر اللافتات وأرقام الغرف والنصوص الأخرى تلقائيًا أثناء التشغيل، ولا حاجة إلى الحفظ.',
        'اسأل: «ماذا كان مكتوبًا على الباب الأخير؟»، «ما رقم الغرفة التي مررنا بها؟». إذا لم أره أقول ذلك بدل التخمين.',
        'تعرض شاشة الذاكرة النصوص المحفوظة لمرافق مبصر. يُحذف كل شيء عند الضغط على إيقاف.'] },
      { id: 'language', title: 'تغيير اللغة', body: [
        'اختر English أو Français أو العربية من الإعدادات أو من أزرار اللغة. تحدّث باللغة التي اخترتها فأستمع وأجيب بها.',
        'تغيير اللغة أثناء التشغيل يستغرق لحظة. يُلغى ما كنت سأقوله باللغة السابقة، ثم أقول «أنا أستمع إليك» باللغة الجديدة.'] },
      { id: 'permissions', title: 'أذونات الكاميرا والميكروفون', body: [
        'إذا رفضت الإذن: على iPhone افتح الإعدادات ثم Safari ثم الكاميرا والميكروفون واختر السؤال أو السماح. على Chrome في Android افتح إعدادات الموقع من شريط العنوان. على الحاسوب استخدم رمز الكاميرا في شريط العنوان.',
        'لا يسمح المتصفح بالكاميرا إلا في صفحة آمنة. إذا ظهر تحذير شهادة، اطلب من مرافقك تثبيت شهادة الحاسوب (القسم التالي).'] },
      { id: 'phone', title: 'استخدام الهاتف', body: [
        'يجب تشغيل الحاسوب مع وصول الهاتف (start-worldoutloud.ps1 -Lan)، ويجب أن يكون الجهازان على شبكة Wi-Fi نفسها.',
        'افتح العنوان الذي يظهره الحاسوب، مثل https://192.168.1.20:8443/dashboard/، ثم أدخل رمز الاقتران المكوّن من ستة أرقام.',
        'في المرة الأولى فقط يجب أن يثق الهاتف بشهادة الحاسوب. iPhone: نزّلها من الرابط في شاشة الاقتران، ثم الإعدادات › عام › VPN وإدارة الجهاز وثبّتها، ثم الإعدادات › عام › حول › إعدادات الثقة بالشهادات وفعّل الثقة الكاملة. Android: الإعدادات › الأمان › تثبيت شهادة › شهادة CA.',
        'أبقِ الشاشة مضاءة أثناء المشي: تتوقف الكاميرا في الهاتف عند قفل الشاشة.'] },
      { id: 'safety', title: 'الحدود والاستخدام الآمن', body: [
        'WorldOutLoud مساعد وليس وسيلة تنقل. استمر في استخدام العصا أو الكلب المرشد.',
        'عدم وجود تنبيه لا يعني أن الطريق خالٍ. لا أرى الدرجات ولا حواف الأرصفة ولا الحفر، ولا أستطيع قياس المسافة.',
        'لا أقول أبدًا إن شيئًا آمن، ولا أتعرف على الأشخاص أو الوجوه. تُغطّى الوجوه قبل عرض أي صورة أو حفظها.',
        'قد تكون الإجابات خاطئة. تحقّق من أي أمر مهم بطريقة أخرى.'] },
    ],
  },
};

export function HelpView({ language, headingRef }: { language: UiLanguage; headingRef?: React.Ref<HTMLHeadingElement> }) {
  const help = HELP[language] ?? HELP.en;
  return <article className="wl-page wl-help" aria-labelledby="wl-help-title">
    <h1 id="wl-help-title" tabIndex={-1} ref={headingRef}>{help.title}</h1>
    <p className="wl-lead">{help.intro}</p>
    <nav className="wl-toc" aria-labelledby="wl-help-contents">
      <h2 id="wl-help-contents" className="wl-eyebrow">{help.contents}</h2>
      <ol>{help.sections.map(s => <li key={s.id}><a href={`#help-${s.id}`} onClick={event => {
        event.preventDefault(); const target = document.getElementById(`help-${s.id}`);
        target?.scrollIntoView({ block: 'start' }); target?.focus({ preventScroll: true });
      }}>{s.title}</a></li>)}</ol>
    </nav>
    {help.sections.map(s => <section key={s.id} className="wl-card wl-help-section" aria-labelledby={`help-${s.id}`}>
      <h2 id={`help-${s.id}`} tabIndex={-1}>{s.title}</h2>
      {s.body.map((p, i) => <p key={i}>{p}</p>)}
    </section>)}
  </article>;
}
