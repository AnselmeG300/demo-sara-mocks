#!/usr/bin/env bash
# Pilotage de la démo SARA / WireMock. Lancer depuis le dossier de la démo :  ./sara-demo.sh aide
set -euo pipefail
cd "$(dirname "$0")"

declare -A PORT=( [cbs]=8081 [gimac]=8082 [maviance]=8083 )
ALL=(cbs gimac maviance)

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32mOK\033[0m  %s\n' "$*"; }
fail() { printf '\033[1;31mERREUR\033[0m %s\n' "$*" >&2; exit 1; }

targets() {                       # "tous" ou un nom de partenaire -> liste
  local t="${1:-tous}"
  if [[ "$t" == "tous" ]]; then echo "${ALL[@]}"; return; fi
  [[ -n "${PORT[$t]:-}" ]] || fail "partenaire inconnu : $t (cbs, gimac, maviance ou tous)"
  echo "$t"
}

wm() { curl -fsS -m 10 "$@"; }    # appel à l'API d'administration WireMock

wait_up() {
  say "Attente du démarrage des services (jusqu'à 2 minutes)"
  for _ in $(seq 1 60); do
    local all=1
    for p in "${ALL[@]}"; do curl -fs -m 2 "http://localhost:${PORT[$p]}/__admin/health" >/dev/null || all=0; done
    curl -fs -m 2 http://localhost:8080/api/status >/dev/null || all=0
    if [[ $all == 1 ]]; then return 0; fi
    sleep 2
  done
  fail "les services ne répondent pas. Voir : docker compose ps et docker compose logs"
}

cmd="${1:-aide}"; shift || true
case "$cmd" in
  demarrer)
    say "Démarrage des conteneurs"
    docker compose up -d
    wait_up
    ip=$(hostname -I 2>/dev/null | awk '{print $1}')
    ok "Démo prête. Application : http://${ip:-localhost}:8080   Sur quoi joue-t-on ? : http://${ip:-localhost}:8090"
    ;;
  etat)
    docker compose ps
    for p in "${ALL[@]}"; do
      n=$(wm "http://localhost:${PORT[$p]}/__admin/mappings" | grep -o '"total" *: *[0-9]*' | grep -o '[0-9]*$' || echo "?")
      echo "  WireMock $p (port ${PORT[$p]}) : $n réponse(s) chargée(s), dont 1 relais vers le vrai service"
    done
    ;;
  capturer)
    for p in $(targets "${1:-tous}"); do
      say "Capture des réponses vues par WireMock $p"
      wm -X POST "http://localhost:${PORT[$p]}/__admin/recordings/snapshot" -H 'Content-Type: application/json' \
        -d '{"persist": true, "repeatsAsScenarios": false, "outputFormat": "IDS"}' >/dev/null
      wm -X DELETE "http://localhost:${PORT[$p]}/__admin/requests" >/dev/null
      ok "$p : $(ls wiremock/$p/mappings | grep -vc '^0[012]-') fichier(s) de réponse dans wiremock/$p/mappings"
    done
    ;;
  couper)
    for p in $(targets "${1:-tous}"); do say "Arrêt du vrai service $p"; docker compose stop "$p" >/dev/null; ok "$p coupé"; done
    ;;
  retablir)
    for p in $(targets "${1:-tous}"); do say "Redémarrage du vrai service $p"; docker compose start "$p" >/dev/null; ok "$p rétabli"; done
    ;;
  scenario)
    name="${1:-}"; f="exemples/$name.json"
    [[ -f "$f" ]] || fail "scénario inconnu. Disponibles : $(ls exemples | sed 's/\.json$//' | tr '\n' ' ')"
    p="${name%%-*}"
    cp "$f" "wiremock/$p/mappings/99-scenario-$name.json"
    wm -X POST "http://localhost:${PORT[$p]}/__admin/mappings/reset" >/dev/null
    ok "Scénario $name actif sur WireMock $p"
    ;;
  annuler-scenarios)
    for p in "${ALL[@]}"; do
      rm -f wiremock/$p/mappings/99-scenario-*.json
      wm -X POST "http://localhost:${PORT[$p]}/__admin/mappings/reset" >/dev/null
    done
    ok "Scénarios retirés"
    ;;
  reinitialiser)
    for p in "${ALL[@]}"; do
      find wiremock/$p/mappings -type f ! -name '00-*' ! -name '01-*' ! -name '02-*' -delete
      find wiremock/$p/__files -type f ! -name '.gitkeep' -delete
      wm -X POST "http://localhost:${PORT[$p]}/__admin/mappings/reset" >/dev/null || true
      wm -X DELETE "http://localhost:${PORT[$p]}/__admin/requests" >/dev/null || true
    done
    curl -fs -X POST http://localhost:8080/api/log/clear >/dev/null || true
    ok "Réponses enregistrées et scénarios supprimés, journal vidé"
    ;;
  auto)
    case "${1:-}" in
      on)  rm -f wiremock/PAUSE; ok "Capture automatique et bascule réel / simulé : actives" ;;
      off) touch wiremock/PAUSE; ok "Capture automatique en pause (bascule comprise) ; ./sara-demo.sh auto on pour reprendre" ;;
      *)   docker compose logs --tail 20 autocapture ;;
    esac
    ;;
  arreter)
    docker compose down
    ok "Démo arrêtée (les réponses enregistrées restent dans wiremock/)"
    ;;
  *)
    cat <<'TXT'
Utilisation : ./sara-demo.sh <commande> [partenaire]

  demarrer                 démarre tout et attend que tout réponde
  etat                     état des conteneurs et nombre de réponses chargées par WireMock
  auto on|off              active ou met en pause la capture automatique (sans argument : derniers messages)
  capturer [p|tous]        capture manuelle (inutile si la capture automatique est active)
  couper   [p|tous]        arrête le vrai service (WireMock rejoue alors les réponses enregistrées)
  retablir [p|tous]        redémarre le vrai service
  scenario <nom>           active un scénario d'exemples/ (gimac-indisponible, maviance-lent, cbs-solde-modifie)
  annuler-scenarios        retire les scénarios
  reinitialiser            efface les réponses enregistrées, les scénarios et le journal
  arreter                  arrête et supprime les conteneurs

  p = cbs, gimac ou maviance
TXT
    ;;
esac
