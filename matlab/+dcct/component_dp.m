function dp_Pa = component_dp(V_m3s, comp, mu_Pas, mu_ref_Pas, rho_kgm3, rho_ref_kgm3)
%COMPONENT_DP Pressure drop of a lumped loop component, SPEC §5.4 power law with density factor (D19).
%   dp_Pa = dcct.component_dp(V_m3s, comp, mu_Pas, mu_ref_Pas, rho_kgm3, rho_ref_kgm3)
%
%   dp = dp_ref*(V/V_ref)^n*(mu/mu_ref)^m*(rho/rho_ref)^(1-m)
%   (fixed geometry, dp = rho*v^2*F(Re), n + m = 2).
%
%   Inputs:
%     V_m3s         volumetric flow through the component [m^3/s], >= 0
%     comp          dp_ref_Pa [Pa], V_ref_lpm [L/min], n [-], m [-]
%     mu_Pas        dynamic viscosity at the operating temperature [Pa s]
%     mu_ref_Pas    dynamic viscosity at the reference temperature [Pa s]
%     rho_kgm3      density at the operating temperature [kg/m^3]
%     rho_ref_kgm3  density at the reference temperature [kg/m^3]
%
%   Output: dp_Pa [Pa].
%   Errors: dcct:component_dp:badInput (negative flow).
%   Python twin: dcct.physics.hydraulics.component_dp.
    if ~(V_m3s >= 0)
        error('dcct:component_dp:badInput', 'component_dp: V_m3s must be >= 0, got %g', V_m3s);
    end
    dp_Pa = comp.dp_ref_Pa * (V_m3s / dcct.lpm_to_m3s(comp.V_ref_lpm))^comp.n ...
        * (mu_Pas / mu_ref_Pas)^comp.m * (rho_kgm3 / rho_ref_kgm3)^(1 - comp.m);
end
