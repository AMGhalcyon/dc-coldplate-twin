function V_m3s = lpm_to_m3s(V_lpm)
%LPM_TO_M3S Convert a volumetric flow from L/min (I/O boundary, SPEC §6) to m^3/s.
%   Python twin: dcct.physics.hydraulics.lpm_to_m3s.
    LPM_PER_M3S = 60000;  % 1 m^3/s = 60 000 L/min
    V_m3s = V_lpm / LPM_PER_M3S;
end
