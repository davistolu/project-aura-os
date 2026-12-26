# The assistant: a small language model served only to this computer, and the timer for
# the daily routines you give it. Connecting it to Claude instead is up to each person.
{ config, lib, ... }:

{
  options.aura.assistant.model = lib.mkOption {
    type = lib.types.str;
    default = "llama3.2:3b";
    description = "Ollama model the assistant uses. It must support tools. Smaller models answer faster.";
  };

  config = lib.mkMerge [
    (lib.mkIf config.aura.features.assistant {
      services.ollama = {
        enable = true;
        host = "127.0.0.1";
        openFirewall = false;
        loadModels = [ config.aura.assistant.model ];
      };
    })
    {
      environment.sessionVariables.AURA_MODEL = config.aura.assistant.model;

      # Runs as you, never as administrator. It exits at once when nothing is due.
      systemd.user.services.aura-routines = {
        description = "AURA assistant routines";
        unitConfig.ConditionPathExists = "%h/.config/aura/profile.json";
        environment = {
          AURA_MODEL = config.aura.assistant.model;
          # The system's own tools, so the assistant can open apps and show notifications.
          PATH = lib.mkForce "/run/wrappers/bin:/run/current-system/sw/bin";
        };
        serviceConfig = {
          Type = "oneshot";
          ExecStart = "/run/current-system/sw/bin/aura routines";
          TimeoutStartSec = "30min";
        };
      };
      systemd.user.timers.aura-routines = {
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "*:0/5";
          RandomizedDelaySec = "20s";
        };
      };
    }
  ];
}
