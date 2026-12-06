Make a markdown to html converter in python. Convert an input markdown txt from stdin and output the html text on the stdout. Write blackbox tests for the program with the unittest library. Do not use a md to html converter library! The name of the program is md2html.py and the test is test_md2html.py
The formatting of the output should be the following:
Every html object has to start in a new line
Nested html object has to be indented with a tabulator (multiple tabulators based on the depth of the element)
The text of a html object also has to start in a new line and has to be indented
If a html element's type is b, strong, i, em, mark, small, del, ins, sub, sup, code, a then dont start a new line
The markdown contains read only checkboxes, and tables.
If a row is more than 80 characters long (not included whitespace, and indentation) then start a new line (not a <br> just a \n!) in the text at the place of the last space before it reaches the 80 character limit
Every th and td element has to have an align="center" property
The table doesnt have a <thead> and <tbody> child element
The checkbox input attributes has to be in this order: type disabled checked (checked only if its checked)

Footnotes has to be handled this way: The syntax of the reference to thefootnotes in the markdown is the following: [^{name of the footnote}]. In the html code the following has to be inserted: <sup><a href="#{name of the footnote}">[{number of the footnote}]</a></sup> The footnotes are defined in the markdown as [^{name of the footnote}]: and the following has to be inserted: <p id="{name of the foornote}">[{number of the footnote}] {content of the footnote}</p>

Pay attention to every instruction, and double check that all of them was interpreted correctly. Make no mistakes.
