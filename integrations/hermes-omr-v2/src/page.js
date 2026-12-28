  // The OMR tab of omr-v2: « Mise de côté ».
  const periods = [['day','24 dernières heures'],['week','7 derniers jours']];
  // A null figure reads « non mesuré », never 0.
  const figuresOf = p => [
    ['Résultats mis de côté', number(p.buffered,0)],
    ['Tokens évités', compact(p.tokens_avoided)],
    ['Coût évité', money(p.cost_avoided_usd), 'estimation, tarif API', p.unpriced > 0 && 'sans '+plural(p.unpriced,'résultat')+' au prix inconnu'],
    ['Relectures', number(p.queries,0), 'fois où le modèle a relu le reste']
  ];
  function Period({title,values}) {
    return h('section',{className:'omr-v2-period'},h('h3',null,title),
      h('div',{className:'omr-figures omr-v2-figures'},figuresOf(values).map(([label,value,...notes])=>h('div',{key:label,className:'omr-figure'},
        h('span',null,label),h('strong',{className:value==='non mesuré'?'omr-unmeasured':''},value),
        h('div',null,notes.map(note=>note && h('small',{key:note},note)))))));
  }
  function Loading() {
    const bar = className => h('i',{className});
    return h('div',{className:'omr-box omr-v2-loading',role:'status','aria-label':'Chargement'},
      bar('omr-v2-bar omr-v2-heading'),
      h('div',{className:'omr-v2-switchline'},bar('omr-v2-track'),bar('omr-v2-bar')),
      bar('omr-v2-bar omr-v2-sentence'),
      periods.map(([id])=>h('div',{key:id,className:'omr-v2-period'},bar('omr-v2-bar omr-v2-heading'),
        h('div',{className:'omr-figures omr-v2-figures'},[0,1,2,3].map(n=>h('i',{key:n,className:'omr-v2-tile'}))))));
  }
  function Page() {
    const [data,setData] = useState(null);
    const [error,setError] = useState(null);
    const [saveError,setSaveError] = useState(null);
    const [saving,setSaving] = useState(false);
    const [tick,setTick] = useState(0);
    // Bumped when a save starts and ends (odd while saving): a read that overlaps one is stale.
    const writes = useRef(0);
    useEffect(() => {
      const timer = setInterval(() => { if (!document.hidden) setTick(x=>x+1); },60000);
      return () => clearInterval(timer);
    }, []);
    useEffect(() => {
      let live = true;
      const seen = writes.current;
      const current = () => live && seen === writes.current && seen % 2 === 0;
      api('buffer').then(
        result => { if (current()) { setData(result); setError(null); } },
        e => { if (current()) setError(e); });
      return () => { live = false; };
    }, [tick]);
    const toggle = async enabled => {
      writes.current++;
      setSaving(true);
      setSaveError(null);
      setData(previous => ({...previous,enabled}));
      try { setData(await post('buffer',{enabled})); }
      catch (e) { setData(previous => ({...previous,enabled:!enabled})); setSaveError(e); }
      finally { writes.current++; setSaving(false); }
    };
    const retry = () => { setError(null); setTick(x=>x+1); };

    return h('main',{className:'omr-root'},
      h('header',{className:'omr-header omr-v2-header'},h('h1',null,'OMR')),
      error && h('div',{className:'omr-notice',role:'alert'},
        h('span',null,statusOf(error) === 404 ? 'Cette page s’affichera au prochain redémarrage de Hermes.' : 'Impossible de lire les données.'),
        h('button',{onClick:retry},'Réessayer')),
      !data ? !error && h(Loading) : h('section',{className:'omr-box'},
        h('h2',null,'Mise de côté'),
        h(SetSwitch,{label:'Mettre de côté les gros résultats d’outils',checked:data.enabled,disabled:saving,onChange:toggle}),
        h('p',{className:'omr-muted'},data.enabled
          ? 'Un gros résultat entre résumé dans la discussion. Le reste est gardé et le modèle peut le relire.'
          : 'Chaque résultat d’outil entre en entier dans la discussion.'),
        saveError && h('p',{className:'omr-set-error',role:'alert'},messageOf(saveError)),
        periods.map(([id,title])=>h(Period,{key:id,title,values:data.periods[id]})),
        h('details',{className:'omr-calculation omr-v2-calculation'},h('summary',null,'Comment c’est calculé'),
          h('p',null,'Un résultat est mis de côté au-dessus de 2\u00a0500 caractères, 8\u00a0000 pour une lecture de fichier.'),
          h('p',null,'Tokens évités : la taille retirée de la discussion, moins ce que le modèle a relu, à 4 caractères par token.'),
          h('p',null,'Coût évité : ces tokens écrits une fois en cache, au tarif API public du modèle de la discussion. Un abonnement n’est pas facturé au token.'),
          h('p',null,'L’estimation ne compte ni les relectures du cache aux messages suivants, qui augmentent le gain, ni les appels en plus dus aux relectures, qui le réduisent.'),
          h('p',null,'Concerne tes discussions. Les cartes Kanban, les tâches planifiées et les agents délégués reçoivent les résultats en entier.'),
          data.since && h('p',null,'Mesuré depuis le '+shortDate(data.since)+'.'))));
  }
