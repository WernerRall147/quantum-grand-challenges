"""What a controlled increment mod 2^n must do, for every entry of the task.

`verify_reversible` calls a reference with the values of the input registers alone, which do not
say how wide the position register is, so each width gets a function of its own: `width_16`
checks a 16-qubit position register.
"""


def controlled_increment(width):
    """The position register plus the coin, mod 2^width. The coin is an input only, so the
    harness checks that it is unchanged."""
    modulus = 1 << width

    def reference(values):
        return {"position": (values["position"] + values["coin"]) % modulus}

    reference.__name__ = f"width_{width}"
    return reference


for _width in range(1, 65):
    globals()[f"width_{_width}"] = controlled_increment(_width)
