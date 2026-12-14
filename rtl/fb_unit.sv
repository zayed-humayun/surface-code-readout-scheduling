// One feedback unit: takes one ancilla result at a time and, for a result of
// 1, triggers that ancilla's conditional X (reset) pulse.
//
// Loaded in cycle t with a busy time F, the unit counts F, F-1, ..., 1 in
// cycles t+1 .. t+F. In cycle t+F it reports `done`, raises `trig` if the
// result was 1, and can already accept its next ancilla.
module fb_unit #(
    parameter int ID_W  = 3,
    parameter int CNT_W = 3
) (
    input  logic             clk,
    input  logic             rst_n,
    input  logic             load,
    input  logic [ID_W-1:0]  load_id,
    input  logic             load_bit,
    input  logic [CNT_W-1:0] load_cnt,
    output logic             free,
    output logic             done,
    output logic             trig,
    output logic [ID_W-1:0]  id
);
    logic [CNT_W-1:0] cnt;
    logic             bit_q;

    assign free = (cnt <= CNT_W'(1));
    assign done = (cnt == CNT_W'(1));
    assign trig = done && bit_q;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cnt   <= '0;
            bit_q <= 1'b0;
            id    <= '0;
        end else if (load) begin
            cnt   <= load_cnt;
            bit_q <= load_bit;
            id    <= load_id;
        end else if (cnt != '0) begin
            cnt <= cnt - CNT_W'(1);
        end
    end
endmodule
