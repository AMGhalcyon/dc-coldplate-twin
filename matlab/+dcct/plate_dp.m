function dp_Pa = plate_dp(plate, fluid, V_m3s, hyd)
%PLATE_DP Pressure drop of one cold plate, E10 (via dcct.coldplate).
%   dp_Pa = dcct.plate_dp(plate, fluid, V_m3s, hyd)
%
%   hyd.plate_dp_model: 'physical' = E10 at V; 'quadratic' = E10 at the reference flow scaled
%   by (V/V_ref)^2 (pure-quadratic system for V8 only, decisions.md D16).
%
%   Inputs:
%     plate  cfg.plate
%     fluid  dcct.props output (rho [kg/m^3], cp, k, mu [Pa s])
%     V_m3s  flow through the plate [m^3/s], >= 0
%     hyd    cfg.hydraulics (plate_dp_model, plate_dp_V_ref_lpm [L/min])
%
%   Output: dp_Pa [Pa]; 0 at zero flow.
%   Errors: dcct:plate_dp:badModel, dcct:plate_dp:badInput (negative flow), and from
%   dcct.coldplate (e.g. dcct:coldplate:turbulent, D8).
%   Python twin: dcct.physics.hydraulics.plate_dp.
    model = hyd.plate_dp_model;
    if ~any(strcmp(model, {'physical', 'quadratic'}))
        error('dcct:plate_dp:badModel', ...
            'plate_dp: plate_dp_model must be ''physical'' or ''quadratic'', got ''%s''', model);
    end
    if ~(V_m3s >= 0)
        error('dcct:plate_dp:badInput', 'plate_dp: V_m3s must be >= 0, got %g', V_m3s);
    end
    if V_m3s == 0
        dp_Pa = 0;
        return
    end
    if strcmp(model, 'physical')
        dp_Pa = dcct.coldplate(plate, fluid, V_m3s).dp_plate_Pa;
        return
    end
    V_ref_m3s = dcct.lpm_to_m3s(hyd.plate_dp_V_ref_lpm);
    dp_Pa = dcct.coldplate(plate, fluid, V_ref_m3s).dp_plate_Pa * (V_m3s / V_ref_m3s)^2;
end
