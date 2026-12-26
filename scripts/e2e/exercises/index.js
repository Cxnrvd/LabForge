"use strict";
// One module per lab slug. Each one exports:
//   runExercise({labId, log}) -> {attackStart, attackEnd, ...}
//   runReset({labId, log})    -> optional, the description's reset steps
//   stopVictim({labId, log})  -> for --break stop-victim
//   stopAgent({labId, log})   -> for --break stop-agent
//   readAlerts({labId, attackStart, log}) -> array of alert _source objects
//   summarizeAlerts(alerts)   -> {total, found, missing, brute_force_rule}
//   stopAttacker()            -> cleanup, called from the test's finally

const registry = {
  "account-compromise-chain": require("./account-compromise-chain.js"),
};

module.exports = {
  get(slug) {
    return registry[slug] || null;
  },
};
