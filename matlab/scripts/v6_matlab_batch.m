function v6_matlab_batch(in_path, out_path)
%V6_MATLAB_BATCH MATLAB side of the V6 cross-check (SPEC §8 V6; decisions.md D23).
%   v6_matlab_batch(in_path, out_path)
%
%   Inputs: in_path  Parquet file, one row per case with the dcct.solve_rack inputs (units as
%     there); out_path  Parquet file written with the dcct.solve_rack_batch output.
%   Base MATLAB only (parquetread/parquetwrite), so CI can run it.
    out = dcct.solve_rack_batch(parquetread(in_path), dcct.load_config());
    parquetwrite(out_path, out);
end
