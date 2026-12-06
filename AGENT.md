Make a markdown to html converter in python. Convert an input markdown txt from stdin and output the html text on the stdout. Write blackbox tests for the program with the unittest library. Do not use a md to html converter library!
The formatting of the output should be the following:
Every html object has to start in a new line
Nested html object has to be indented with a tabulator (multiple tabulators based on the depth of the element)
The text of a html object also has to start in a new line and has to be indented
If a html element's type is b, strong, i, em, mark, small, del, ins, sub, sup then dont start a new line
The markdown contains read only checkboxes, and tables.
If a row is more than 80 characters long then start a new line (not a <br> just a \n!) in the text at the place of the last space before it reaches the 80 character limit
