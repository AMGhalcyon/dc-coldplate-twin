function [fRe_fanning, Nu_fd] = shah_london(alpha)
%SHAH_LONDON Fully-developed laminar rectangular-duct friction and Nusselt number (E3).
%   [fRe_fanning, Nu_fd] = dcct.shah_london(alpha)
%
%   Input:
%     alpha        channel aspect ratio min/max, 0 <= alpha <= 1 [-]
%   Outputs:
%     fRe_fanning  Fanning friction factor times Re [-] (Darcy = 4x Fanning)
%     Nu_fd        Shah & London (1978) Nu_H1 [-]
%
%   Limits (V1): alpha = 0 -> 24, 8.235; alpha = 1 -> 14.23, 3.61.
%   Python twin: dcct.physics.coldplate.shah_london.
    a = alpha;
    fRe_fanning = 24 * (1 - 1.3553*a + 1.9467*a^2 - 1.7012*a^3 + 0.9564*a^4 - 0.2537*a^5);
    Nu_fd = 8.235 * (1 - 2.0421*a + 3.0853*a^2 - 2.4765*a^3 + 1.0578*a^4 - 0.1861*a^5);
end
