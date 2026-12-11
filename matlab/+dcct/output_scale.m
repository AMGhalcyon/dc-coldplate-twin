function scale = output_scale(name, ref)
%OUTPUT_SCALE Scale of output NAME for the V9/V6 comparison (decisions.md D20 item 15).
%   scale = dcct.output_scale(name, ref)
%
%   Powers (W_pump_tcs_W, W_pump_fws_W, W_fan_W, W_chiller_W, P_IT_W, P_cool_W, P_total_W):
%   |P_total_W| of the reference case. Temperatures (names starting 'T_'): the reference value in
%   kelvin. Everything else: |reference value|.
%
%   Inputs: name  output field name (char); ref  reference output struct.
%   Output: scale [same unit as the output].
%   Python twin: dcct.physics.compare.output_scale.
    KELVIN_OFFSET = 273.15;
    POWER_KEYS = {'P_IT_W', 'W_pump_tcs_W', 'W_pump_fws_W', 'W_fan_W', 'W_chiller_W', ...
        'P_cool_W', 'P_total_W'};
    if any(strcmp(name, POWER_KEYS))
        scale = abs(ref.P_total_W);
    elseif startsWith(name, 'T_')
        scale = ref.(name) + KELVIN_OFFSET;
    else
        scale = abs(ref.(name));
    end
end
