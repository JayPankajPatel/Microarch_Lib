{
  description = "CMOS5L trial of fabric_protocol_emulator_proj on FABulous v2.3.1";
  inputs.fabulous.url = "github:FPGA-Research/FABulous/v2.3.1";
  nixConfig = {
    extra-substituters = [ "https://nix-cache.fossi-foundation.org" ];
    extra-trusted-public-keys = [
      "nix-cache.fossi-foundation.org:3+K59iFwXqKsL7BNu6Guy0v+uTlwsxYQxjspXzqLYQs="
    ];
  };
  outputs =
    { self, fabulous, ... }:
    let
      system = "x86_64-linux";
    in
    {
      devShells.${system}.default = fabulous.lib.${system}.mkConsumerShell {
        extraPackages = pkgs: with pkgs; [ iverilog gnumake ];
      };
    };
}
